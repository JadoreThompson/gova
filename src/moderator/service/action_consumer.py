import asyncio
import logging
import uuid
from collections.abc import Callable, Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field

from aiokafka import AIOKafkaConsumer, ConsumerRecord, TopicPartition
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from core.db.session import get_db_session
from event.dlq import DeadLetterRouter
from moderator.enums import (
    ModeratorActionAuditEvent,
    ModeratorActionStatus,
    ModeratorPlatform,
)
from moderator.event import ActionRequestedEvent, parse_action_requested_event
from moderator.executor.base import PlatformActionExecutor
from moderator.executor.schema import ActionResult
from moderator.schema import ModeratorActionAuditLogCreate
from moderator.service.action import ModeratorActionService
from moderator.service.audit import ModeratorActionAuditService

# States an action can be executed from: requested by the runtime without
# needing approval, or approved by a user.
EXECUTABLE_STATUSES = (ModeratorActionStatus.PENDING, ModeratorActionStatus.APPROVED)
# States no event may move an action out of.
TERMINAL_STATUSES = (
    ModeratorActionStatus.COMPLETE,
    ModeratorActionStatus.REJECTED,
    ModeratorActionStatus.FAILED,
)


@dataclass
class _BatchPlan:
    """What to do with the events of one batch, decided before execution."""

    awaiting_approval: set[uuid.UUID] = field(default_factory=set)
    already_performed: set[uuid.UUID] = field(default_factory=set)
    exhausted: dict[uuid.UUID, ActionRequestedEvent] = field(default_factory=dict)
    execute: dict[uuid.UUID, ActionRequestedEvent] = field(default_factory=dict)
    attempts: dict[uuid.UUID, int] = field(default_factory=dict)


class ActionEventConsumer:
    """Consumes ACTION_REQUESTED events and is the single place moderator
    actions get executed.

    Batches are processed in two short transactions around the platform calls,
    and offsets are committed manually only once a batch's state, audit logs
    and retry/DLQ events have been persisted. Execution is idempotent: before
    every attempt the audit log is checked for a previous successful run, and
    the platform executors check the platform itself.
    """

    def __init__(
        self,
        kafka_consumer: AIOKafkaConsumer,
        executors: Mapping[ModeratorPlatform, PlatformActionExecutor],
        action_service: ModeratorActionService,
        audit_service: ModeratorActionAuditService,
        dead_letter_router: DeadLetterRouter,
        *,
        batch_size: int = 100,
        interval: float = 1.0,
        session_factory: Callable[
            [], AbstractAsyncContextManager[AsyncSession]
        ] = get_db_session,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be greater than zero")
        if interval <= 0:
            raise ValueError("interval must be greater than zero")

        self._kafka_consumer = kafka_consumer
        self._executors = dict(executors)
        self._action_service = action_service
        self._audit_service = audit_service
        self._dead_letter_router = dead_letter_router
        self._batch_size = batch_size
        self._interval = interval
        self._session_factory = session_factory
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def batch_size(self) -> int:
        return self._batch_size

    @property
    def interval(self) -> float:
        return self._interval

    async def run(self) -> None:
        while True:
            try:
                processed = await self.process_messages()
            except Exception:
                self._logger.exception("Failed to process moderator action batch")
                processed = 0

            if processed == 0:
                await asyncio.sleep(self._interval)

    async def process_messages(self) -> int:
        result = await self._kafka_consumer.getmany(
            timeout_ms=max(1, int(self._interval * 1000)),
            max_records=self._batch_size,
        )
        batches = {tp: records for tp, records in result.items() if records}
        if not batches:
            return 0

        events: list[ActionRequestedEvent] = []
        for records in batches.values():
            for record in records:
                event = self._parse_record(record)
                if event is not None:
                    events.append(event)

        try:
            await self.process_events(events)
        except Exception:
            # Nothing was committed: rewind so the whole batch is redelivered.
            # The audit log check makes reprocessing it safe.
            for tp, records in batches.items():
                self._kafka_consumer.seek(tp, records[0].offset)
            raise

        await self._commit(batches)
        return sum(len(records) for records in batches.values())

    async def _commit(
        self, batches: Mapping[TopicPartition, list[ConsumerRecord]]
    ) -> None:
        await self._kafka_consumer.commit(
            {tp: records[-1].offset + 1 for tp, records in batches.items()}
        )

    def _parse_record(self, record: ConsumerRecord) -> ActionRequestedEvent | None:
        try:
            return parse_action_requested_event(record.value)
        except (ValidationError, ValueError, TypeError):
            self._logger.warning(
                "Ignoring invalid moderator action event at %s:%s offset %s",
                record.topic,
                record.partition,
                record.offset,
            )
            return None

    async def process_events(self, events: list[ActionRequestedEvent]) -> None:
        if not events:
            return

        async with self._session_factory() as db_sess:
            plan = await self._plan(events, db_sess)
            await db_sess.commit()

        results = dict(
            zip(
                plan.execute,
                await asyncio.gather(
                    *(self._execute(event) for event in plan.execute.values())
                ),
            )
        )

        async with self._session_factory() as db_sess:
            await self._persist_results(plan, results, db_sess)
            await db_sess.commit()

    async def _plan(
        self, events: list[ActionRequestedEvent], db_sess: AsyncSession
    ) -> _BatchPlan:
        plan = _BatchPlan()
        events = await self._action_service.create_many(events, db_sess)
        actions = await self._action_service.get_many(
            (event.action.id for event in events), db_sess
        )
        statuses = {id: action.status for id, action in actions.items()}

        candidates: dict[uuid.UUID, ActionRequestedEvent] = {}
        for event in events:
            action_id = event.action.id
            status = statuses.get(action_id)
            if status is None or action_id in candidates:
                continue
            if status in TERMINAL_STATUSES:
                self._logger.info(
                    "Skipping action '%s' already in state '%s'", action_id, status
                )
                continue
            if status == ModeratorActionStatus.PENDING and event.requires_approval:
                plan.awaiting_approval.add(action_id)
                statuses[action_id] = ModeratorActionStatus.AWAITING_APPROVAL
                continue
            if status in EXECUTABLE_STATUSES:
                candidates[action_id] = event

        # Checked before every attempt, so redelivered or retried events never
        # repeat an operation a previous run already performed.
        plan.already_performed = await self._audit_service.find_performed(
            candidates, db_sess
        )
        for action_id, event in candidates.items():
            if action_id in plan.already_performed:
                continue
            if self._dead_letter_router.is_exhausted(actions[action_id].attempts):
                plan.exhausted[action_id] = event
            else:
                plan.execute[action_id] = event

        await self._action_service.update_status_many(
            plan.awaiting_approval,
            ModeratorActionStatus.AWAITING_APPROVAL,
            db_sess,
            from_statuses=[ModeratorActionStatus.PENDING],
        )
        await self._action_service.update_status_many(
            plan.already_performed,
            ModeratorActionStatus.COMPLETE,
            db_sess,
            from_statuses=EXECUTABLE_STATUSES,
        )
        # Attempts that never get to persist a result (e.g. a crash mid-call)
        # still count towards the limit.
        plan.attempts = await self._action_service.increment_attempts(
            plan.execute, db_sess
        )
        audits = await self._dead_letter(
            plan.exhausted,
            {id: actions[id].attempts for id in plan.exhausted},
            db_sess,
        )
        await self._audit_service.record_many(audits, db_sess)
        return plan

    async def _execute(self, event: ActionRequestedEvent) -> ActionResult:
        executor = self._executors.get(event.platform)
        if executor is None:
            return ActionResult(
                performed=False,
                success=False,
                error_msg=f"No executor configured for platform '{event.platform}'",
            )

        try:
            return await executor.execute_action(
                event.action, **event.execution_context()
            )
        except Exception as e:
            self._logger.exception("Executor raised for action '%s'", event.action.id)
            return ActionResult(performed=False, success=False, error_msg=str(e))

    async def _persist_results(
        self,
        plan: _BatchPlan,
        results: dict[uuid.UUID, ActionResult],
        db_sess: AsyncSession,
    ) -> None:
        audits: list[ModeratorActionAuditLogCreate] = []
        complete: set[uuid.UUID] = set()
        retry: dict[uuid.UUID, ActionRequestedEvent] = {}

        for action_id, result in results.items():
            event = plan.execute[action_id]
            attempt = plan.attempts.get(action_id)
            if result.success:
                complete.add(action_id)
                audit_event = (
                    ModeratorActionAuditEvent.PERFORMED
                    if result.performed
                    # Done successfully without performing it: a previous run
                    # already did.
                    else ModeratorActionAuditEvent.ALREADY_PERFORMED
                )
                audits.append(self._audit(event, audit_event, attempt))
            else:
                retry[action_id] = event
                audits.append(
                    self._audit(
                        event,
                        ModeratorActionAuditEvent.EXECUTION_FAILED,
                        attempt,
                        result.error_msg,
                    )
                )

        await self._action_service.update_status_many(
            complete,
            ModeratorActionStatus.COMPLETE,
            db_sess,
            from_statuses=EXECUTABLE_STATUSES,
        )

        dead: dict[uuid.UUID, ActionRequestedEvent] = {}
        for action_id, event in retry.items():
            attempt = plan.attempts.get(action_id, 0)
            if self._dead_letter_router.is_exhausted(attempt):
                dead[action_id] = event
                continue
            await self._dead_letter_router.route(event, attempt, db_sess)
            self._logger.warning(
                "Action '%s' failed on attempt %s; scheduled for retry",
                action_id,
                attempt,
            )

        audits += await self._dead_letter(dead, plan.attempts, db_sess)
        await self._audit_service.record_many(audits, db_sess)

    async def _dead_letter(
        self,
        events: Mapping[uuid.UUID, ActionRequestedEvent],
        attempts: Mapping[uuid.UUID, int],
        db_sess: AsyncSession,
    ) -> list[ModeratorActionAuditLogCreate]:
        """Routes actions that ran out of attempts to the DLQ and marks them
        failed. Returns the audit entries to record."""
        audits = []
        for action_id, event in events.items():
            attempt = attempts.get(action_id, 0)
            await self._dead_letter_router.route(event, attempt, db_sess)
            self._logger.error(
                "Action '%s' failed after %s attempts; moved to the DLQ",
                action_id,
                attempt,
            )
            audits.append(
                self._audit(event, ModeratorActionAuditEvent.FAILED, attempt)
            )

        await self._action_service.update_status_many(
            events,
            ModeratorActionStatus.FAILED,
            db_sess,
            from_statuses=EXECUTABLE_STATUSES,
        )
        return audits

    @staticmethod
    def _audit(
        event: ActionRequestedEvent,
        audit_event: ModeratorActionAuditEvent,
        attempt: int | None = None,
        detail: str | None = None,
    ) -> ModeratorActionAuditLogCreate:
        return ModeratorActionAuditLogCreate(
            action_id=event.action.id,
            moderator_id=event.moderator_id,
            event=audit_event,
            requester=event.requester,
            attempt=attempt,
            detail=detail,
        )
