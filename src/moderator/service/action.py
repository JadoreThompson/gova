from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from event.publisher import EventPublisher
from lib.util import get_datetime
from moderator.enums import ModeratorActionAuditEvent, ModeratorActionStatus
from moderator.event import ActionRequestedEvent, action_requested_event_adapter
from moderator.exception import (
    ModeratorActionNotAwaitingApprovalException,
    ModeratorActionNotFoundException,
)
from moderator.model import Moderator, ModeratorAction
from moderator.schema import (
    ModeratorActionAuditLogCreate,
    ModeratorActionDailyStatsResponse,
    ModeratorActionDetailResponse,
    ModeratorActionResponse,
    ModeratorActionStatsResponse,
)
from moderator.service.audit import ModeratorActionAuditService
from moderator.service.moderator import ModeratorService


class ModeratorActionService:
    """Persists moderator action state.

    Audit entries are written through ``ModeratorActionAuditService``, which
    stays independent of action state; this service only coordinates the two
    for user decisions.
    """

    def __init__(
        self,
        moderator_service: ModeratorService,
        audit_service: ModeratorActionAuditService,
        event_publisher: EventPublisher,
    ) -> None:
        self._moderator_service = moderator_service
        self._audit_service = audit_service
        self._event_publisher = event_publisher

    async def list(
        self,
        moderator_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        status: ModeratorActionStatus | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[ModeratorActionResponse], bool]:
        await self._moderator_service.get(moderator_id, user_id, db_sess)

        stmt = (
            sa.select(ModeratorAction)
            .where(ModeratorAction.moderator_id == moderator_id)
            .order_by(ModeratorAction.created_at.desc(), ModeratorAction.id)
        )
        if status is not None:
            stmt = stmt.where(ModeratorAction.status == status)

        result = await db_sess.scalars(stmt.offset((page - 1) * limit).limit(limit + 1))
        actions = list(result.all())
        has_next = len(actions) > limit
        return [
            ModeratorActionResponse.from_model(action) for action in actions[:limit]
        ], has_next

    async def stats(
        self,
        moderator_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> ModeratorActionStatsResponse:
        """Action counts for a moderator, grouped by status and type."""
        await self._moderator_service.get(moderator_id, user_id, db_sess)

        by_status = {status.value: 0 for status in ModeratorActionStatus}
        status_rows = await db_sess.execute(
            sa.select(ModeratorAction.status, sa.func.count())
            .where(ModeratorAction.moderator_id == moderator_id)
            .group_by(ModeratorAction.status)
        )
        for status, count in status_rows:
            by_status[ModeratorActionStatus(status).value] = count

        type_rows = await db_sess.execute(
            sa.select(ModeratorAction.type, sa.func.count())
            .where(ModeratorAction.moderator_id == moderator_id)
            .group_by(ModeratorAction.type)
            .order_by(ModeratorAction.type)
        )
        by_type = {action_type: count for action_type, count in type_rows}
        return ModeratorActionStatsResponse(
            total=sum(by_status.values()),
            by_status=by_status,
            by_type=by_type,
        )

    async def daily_stats(
        self,
        moderator_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        days: int = 7,
        now: datetime | None = None,
    ) -> list[ModeratorActionDailyStatsResponse]:
        """Daily action counts by status for the last ``days`` UTC days.

        One point is returned per calendar day, oldest first, including days
        with no actions.
        """
        if days < 1:
            raise ValueError("days must be greater than zero")
        await self._moderator_service.get(moderator_id, user_id, db_sess)

        now = now or get_datetime()
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        else:
            now = now.astimezone(UTC)
        end_date = now.date()
        start_date = end_date - timedelta(days=days - 1)
        start_dt = datetime.combine(start_date, time.min, tzinfo=UTC)
        end_dt = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=UTC)

        day_expr = sa.cast(
            sa.func.timezone("UTC", ModeratorAction.created_at), sa.Date
        )
        rows = await db_sess.execute(
            sa.select(day_expr, ModeratorAction.status, sa.func.count())
            .where(
                ModeratorAction.moderator_id == moderator_id,
                ModeratorAction.created_at >= start_dt,
                ModeratorAction.created_at < end_dt,
            )
            .group_by(day_expr, ModeratorAction.status)
        )

        counts_by_day: dict[date, dict[str, int]] = {
            start_date + timedelta(days=offset): {
                status.value: 0 for status in ModeratorActionStatus
            }
            for offset in range(days)
        }
        for day, status, count in rows:
            if isinstance(day, datetime):
                day = day.date()
            if day in counts_by_day:
                counts_by_day[day][ModeratorActionStatus(status).value] = count

        return [
            ModeratorActionDailyStatsResponse(
                date=day,
                total=sum(counts.values()),
                by_status=counts,
            )
            for day, counts in counts_by_day.items()
        ]

    async def get(
        self,
        moderator_id: uuid.UUID,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> ModeratorActionDetailResponse:
        action = await self._get_owned(moderator_id, action_id, user_id, db_sess)
        audit_logs = await self._audit_service.list_for_action(action.id, db_sess)
        return ModeratorActionDetailResponse(
            **ModeratorActionResponse.from_model(action).model_dump(),
            audit_logs=audit_logs,
        )

    async def approve(
        self,
        moderator_id: uuid.UUID,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> ModeratorActionResponse:
        """Approves an action awaiting approval and requests its execution.

        The status change, audit entry and ACTION_REQUESTED event (through the
        outbox) commit together, so an approved action is always submitted.
        """
        requester = str(user_id)
        action = await self._decide(
            moderator_id,
            action_id,
            user_id,
            ModeratorActionStatus.APPROVED,
            ModeratorActionAuditEvent.APPROVED,
            db_sess,
        )
        await self._event_publisher.publish(
            self._to_requested_event(action, requester),
            KAFKA_MODERATOR_ACTIONS_TOPIC,
            db_sess,
        )
        return ModeratorActionResponse.from_model(action)

    async def reject(
        self,
        moderator_id: uuid.UUID,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> ModeratorActionResponse:
        """Rejects an action awaiting approval. Rejected actions are final and
        never submitted for execution."""
        action = await self._decide(
            moderator_id,
            action_id,
            user_id,
            ModeratorActionStatus.REJECTED,
            ModeratorActionAuditEvent.REJECTED,
            db_sess,
        )
        return ModeratorActionResponse.from_model(action)

    async def _decide(
        self,
        moderator_id: uuid.UUID,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        status: ModeratorActionStatus,
        audit_event: ModeratorActionAuditEvent,
        db_sess: AsyncSession,
    ) -> ModeratorAction:
        action = await self._get_owned(
            moderator_id, action_id, user_id, db_sess, lock=True
        )
        if action.status != ModeratorActionStatus.AWAITING_APPROVAL:
            raise ModeratorActionNotAwaitingApprovalException()

        action.status = status
        action.updated_at = get_datetime()
        # The requester comes from a JWT the router already validated, so the
        # audit log records it as is.
        await self._audit_service.record(
            ModeratorActionAuditLogCreate(
                action_id=action.id,
                moderator_id=action.moderator_id,
                event=audit_event,
                requester=str(user_id),
            ),
            db_sess,
        )
        await db_sess.flush()
        return action

    @staticmethod
    def _to_requested_event(
        action: ModeratorAction, requester: str
    ) -> ActionRequestedEvent:
        return action_requested_event_adapter.validate_python(
            {
                "moderator_id": action.moderator_id,
                "platform": action.platform,
                "action": action.params,
                **action.context,
                "requester": requester,
                "requires_approval": False,
            }
        )

    async def _get_owned(
        self,
        moderator_id: uuid.UUID,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        lock: bool = False,
    ) -> ModeratorAction:
        await self._moderator_service.get(moderator_id, user_id, db_sess)

        stmt = sa.select(ModeratorAction).where(
            ModeratorAction.id == action_id,
            ModeratorAction.moderator_id == moderator_id,
        )
        if lock:
            stmt = stmt.with_for_update()

        action = await db_sess.scalar(stmt)
        if action is None:
            raise ModeratorActionNotFoundException()
        return action

    async def create_many(
        self, events: Sequence[ActionRequestedEvent], db_sess: AsyncSession
    ) -> list[ActionRequestedEvent]:
        """Inserts a pending row per requested action, ignoring rows that
        already exist so redelivered events never reset an action's state.

        Returns the events that have a row, dropping those whose moderator no
        longer exists.
        """
        if not events:
            return []

        moderator_ids = await db_sess.scalars(
            sa.select(Moderator.id).where(
                Moderator.id.in_({event.moderator_id for event in events})
            )
        )
        existing = set(moderator_ids.all())
        events = [event for event in events if event.moderator_id in existing]
        if not events:
            return []

        now = get_datetime()
        rows = {}
        for event in events:
            rows.setdefault(
                event.action.id,
                {
                    "id": event.action.id,
                    "moderator_id": event.moderator_id,
                    "platform": event.platform,
                    "type": event.action.type,
                    "params": event.action.model_dump(mode="json"),
                    "context": event.execution_context(),
                    "status": ModeratorActionStatus.PENDING,
                    "requires_approval": event.requires_approval,
                    "requester": event.requester,
                    "attempts": 0,
                    "created_at": now,
                    "updated_at": now,
                },
            )

        await db_sess.execute(
            pg_insert(ModeratorAction)
            .values(list(rows.values()))
            .on_conflict_do_nothing(index_elements=[ModeratorAction.id])
        )
        return events

    async def get_many(
        self, action_ids: Iterable[uuid.UUID], db_sess: AsyncSession
    ) -> dict[uuid.UUID, ModeratorActionResponse]:
        ids = list(set(action_ids))
        if not ids:
            return {}

        result = await db_sess.scalars(
            sa.select(ModeratorAction).where(ModeratorAction.id.in_(ids))
        )
        return {
            action.id: ModeratorActionResponse.from_model(action) for action in result
        }

    async def increment_attempts(
        self, action_ids: Iterable[uuid.UUID], db_sess: AsyncSession
    ) -> dict[uuid.UUID, int]:
        """Counts one more execution attempt per action, returning the totals."""
        ids = list(set(action_ids))
        if not ids:
            return {}

        result = await db_sess.execute(
            sa.update(ModeratorAction)
            .where(ModeratorAction.id.in_(ids))
            .values(
                attempts=ModeratorAction.attempts + 1, updated_at=get_datetime()
            )
            .returning(ModeratorAction.id, ModeratorAction.attempts)
        )
        return {row.id: row.attempts for row in result}

    async def update_status_many(
        self,
        action_ids: Iterable[uuid.UUID],
        status: ModeratorActionStatus,
        db_sess: AsyncSession,
        *,
        from_statuses: Iterable[ModeratorActionStatus],
    ) -> set[uuid.UUID]:
        """Moves the actions currently in one of ``from_statuses`` to
        ``status`` in one statement. Actions in any other state are left
        untouched, so a stale or duplicate update can never move an action
        backwards. Returns the ids that were updated."""
        ids = list(set(action_ids))
        if not ids:
            return set()

        result = await db_sess.scalars(
            sa.update(ModeratorAction)
            .where(
                ModeratorAction.id.in_(ids),
                ModeratorAction.status.in_(list(from_statuses)),
            )
            .values(status=status, updated_at=get_datetime())
            .returning(ModeratorAction.id)
        )
        return set(result.all())
