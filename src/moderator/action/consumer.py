from __future__ import annotations

import asyncio
import logging

from aiokafka import AIOKafkaConsumer, ConsumerRecord
from pydantic import TypeAdapter, ValidationError

from core.db.session import get_db_session
from moderator.action.discord import DiscordAction
from moderator.action.enums import ActionStatus
from moderator.action.execution import ActionExecutionError
from moderator.action.schema import ActionExecutionClaim
from moderator.action.service import ModeratorActionService
from moderator.action.twitch import TwitchAction
from moderator.adapter.executor import PlatformActionExecutor
from moderator.enums import ModeratorPlatform
from moderator.event import (
    ModeratorActionEvent,
    ModeratorActionRequestEvent,
    parse_moderator_event,
)

_discord_action_adapter = TypeAdapter(DiscordAction)
_twitch_action_adapter = TypeAdapter(TwitchAction)


class ModeratorActionConsumer:
    """Consumes action events and approval requests, persists and executes them."""

    def __init__(
        self,
        kafka_consumer: AIOKafkaConsumer,
        action_service: ModeratorActionService,
        discord_executor: PlatformActionExecutor,
        twitch_executor: PlatformActionExecutor,
        *,
        batch_size: int = 100,
        interval: float = 1.0,
        max_attempts: int = 3,
        retry_backoff: float = 0.5,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be greater than zero")
        if interval <= 0:
            raise ValueError("interval must be greater than zero")
        if max_attempts < 1:
            raise ValueError("max_attempts must be greater than zero")

        self._kafka_consumer = kafka_consumer
        self._action_service = action_service
        self._executors: dict[ModeratorPlatform, PlatformActionExecutor] = {
            ModeratorPlatform.DISCORD: discord_executor,
            ModeratorPlatform.TWITCH: twitch_executor,
        }
        self._batch_size = batch_size
        self._interval = interval
        self._max_attempts = max_attempts
        self._retry_backoff = retry_backoff
        self._pending_records: list[ConsumerRecord] = []
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def batch_size(self) -> int:
        return self._batch_size

    @property
    def interval(self) -> float:
        return self._interval

    async def process_messages(self) -> int:
        if not self._pending_records:
            result = await self._kafka_consumer.getmany(
                timeout_ms=max(1, int(self._interval * 1000)),
                max_records=self._batch_size,
            )
            records = [
                record
                for partition_records in result.values()
                for record in partition_records
            ]
            if not records:
                return 0
            self._pending_records = records

        records = list(self._pending_records)
        await self.process_records(records)
        await self._kafka_consumer.commit()
        self._pending_records.clear()
        return len(records)

    async def process_records(self, records: list[ConsumerRecord]) -> None:
        action_events: list[ModeratorActionEvent] = []
        request_events: list[ModeratorActionRequestEvent] = []

        for record in records:
            event = self._parse_record(record)
            if isinstance(event, ModeratorActionEvent):
                action_events.append(event)
            elif isinstance(event, ModeratorActionRequestEvent):
                request_events.append(event)

        if action_events:
            async with get_db_session() as db_sess:
                await self._action_service.insert_actions(
                    action_events, db_sess
                )
            auto_execute_ids = list(
                dict.fromkeys(
                    event.action_id
                    for event in action_events
                    if event.status == ActionStatus.APPROVED
                )
            )
            for action_id in auto_execute_ids:
                await self._execute_action(action_id)

        for request in request_events:
            await self._execute_action(request.action_id)

    def _parse_record(self, record: ConsumerRecord):
        try:
            return parse_moderator_event(record.value)
        except (UnicodeDecodeError, ValidationError, ValueError, TypeError):
            self._logger.warning("Ignoring invalid moderator action event")
            return None

    def _parse_action(self, claim: ActionExecutionClaim):
        if claim.platform == ModeratorPlatform.DISCORD.value:
            return _discord_action_adapter.validate_python(claim.action_params)
        if claim.platform == ModeratorPlatform.TWITCH.value:
            return _twitch_action_adapter.validate_python(claim.action_params)
        raise ActionExecutionError(
            f"Unsupported platform: {claim.platform}", retryable=False
        )

    async def _execute_action(self, action_id) -> None:
        while True:
            async with get_db_session() as db_sess:
                claim = await self._action_service.claim_for_execution(
                    action_id,
                    db_sess,
                    max_attempts=self._max_attempts,
                )
            if claim is None:
                return

            try:
                executor = self._executors.get(ModeratorPlatform(claim.platform))
            except ValueError:
                executor = None
            if executor is None:
                await self._record_failure(
                    claim,
                    f"Unsupported platform: {claim.platform}",
                    retryable=False,
                )
                return

            try:
                action = self._parse_action(claim)
                result = await executor.execute_action(
                    action,
                    claim.context,
                    claim.platform_user_id,
                )
            except ActionExecutionError as exc:
                retryable = exc.retryable
                error_msg = str(exc)
            except ValidationError as exc:
                retryable = False
                error_msg = f"Invalid action payload: {exc}"
            except Exception as exc:
                retryable = True
                error_msg = f"{type(exc).__name__}: {exc}"
            else:
                async with get_db_session() as db_sess:
                    await self._action_service.record_execution_success(
                        action_id,
                        performed=result.performed,
                        already_performed=result.already_performed,
                        details=result.details,
                        db_sess=db_sess,
                    )
                return

            if retryable and claim.attempts < self._max_attempts:
                self._logger.warning(
                    "Action '%s' execution attempt %s failed; retrying: %s",
                    action_id,
                    claim.attempts,
                    error_msg,
                )
                await asyncio.sleep(self._retry_backoff * claim.attempts)
                continue

            await self._record_failure(claim, error_msg, retryable=retryable)
            return

    async def _record_failure(
        self,
        claim: ActionExecutionClaim,
        error_msg: str,
        *,
        retryable: bool,
    ) -> None:
        self._logger.error(
            "Action '%s' failed after %s attempt(s): %s",
            claim.action_id,
            claim.attempts,
            error_msg,
        )
        async with get_db_session() as db_sess:
            await self._action_service.record_execution_failure(
                claim.action_id,
                error_msg=error_msg,
                attempts=claim.attempts,
                retryable=retryable,
                db_sess=db_sess,
            )

    async def run(self) -> None:
        while True:
            try:
                processed = await self.process_messages()
            except Exception:
                self._logger.exception(
                    "Failed to process moderator action batch; will replay"
                )
                await asyncio.sleep(self._interval)
                continue
            if processed == 0:
                await asyncio.sleep(self._interval)
