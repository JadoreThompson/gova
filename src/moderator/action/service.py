from __future__ import annotations

import uuid
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from config import KAFKA_MODERATOR_ACTION_REQUESTS_TOPIC
from event.publisher import EventPublisher
from lib.util import get_datetime
from moderator.action.enums import ActionAuditEvent, ActionStatus
from moderator.action.model import ModeratorAction, ModeratorActionAudit
from moderator.action.schema import (
    ActionExecutionClaim,
    ActionResponse,
)
from moderator.event import ModeratorActionEvent, ModeratorActionRequestEvent
from moderator.exception import (
    ModeratorActionConflictException,
    ModeratorActionNotFoundException,
    ModeratorNotFoundException,
)
from moderator.model import Moderator


class ModeratorActionService:
    def __init__(self, event_publisher: EventPublisher):
        self._event_publisher = event_publisher

    async def _get_owned_action(
        self,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        lock: bool = False,
    ) -> ModeratorAction:
        stmt = (
            sa.select(ModeratorAction)
            .join(Moderator, Moderator.id == ModeratorAction.moderator_id)
            .where(
                ModeratorAction.id == action_id,
                Moderator.user_id == user_id,
            )
        )
        if lock:
            stmt = stmt.with_for_update()
        action = await db_sess.scalar(stmt)
        if action is None:
            raise ModeratorActionNotFoundException()
        return action

    async def list(
        self,
        moderator_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        statuses: list[ActionStatus] | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[ActionResponse], bool]:
        moderator = await db_sess.scalar(
            sa.select(Moderator.id).where(
                Moderator.id == moderator_id,
                Moderator.user_id == user_id,
            )
        )
        if moderator is None:
            raise ModeratorNotFoundException()

        stmt = (
            sa.select(ModeratorAction)
            .where(ModeratorAction.moderator_id == moderator_id)
            .order_by(ModeratorAction.created_at.desc(), ModeratorAction.id.desc())
        )
        if statuses:
            values: set[str] = set()
            for status in statuses:
                value = getattr(status, "value", status)
                if value == ActionStatus.APPROVED.value:
                    values.update(
                        {ActionStatus.APPROVED.value, ActionStatus.EXECUTING.value}
                    )
                else:
                    values.add(value)
            stmt = stmt.where(ModeratorAction.status.in_(values))

        result = await db_sess.execute(
            stmt.offset((page - 1) * limit).limit(limit + 1)
        )
        actions = list(result.scalars().all())
        has_next = len(actions) > limit
        return (
            [ActionResponse.from_model(action) for action in actions[:limit]],
            has_next,
        )

    async def get(
        self,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> ActionResponse:
        action = await self._get_owned_action(action_id, user_id, db_sess)
        return ActionResponse.from_model(action)

    async def approve(
        self,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> ActionResponse:
        action = await self._get_owned_action(
            action_id, user_id, db_sess, lock=True
        )
        if (
            action.status != ActionStatus.AWAITING_APPROVAL.value
            or action.approved_at is not None
        ):
            raise ModeratorActionConflictException()

        now = get_datetime()
        action.status = ActionStatus.APPROVED.value
        action.approved_by = user_id
        action.approved_at = now
        action.updated_at = now
        db_sess.add(
            ModeratorActionAudit(
                action_id=action.id,
                moderator_id=action.moderator_id,
                event=ActionAuditEvent.APPROVED.value,
                actor_user_id=user_id,
                data={},
            )
        )
        await db_sess.flush()

        await self._event_publisher.publish(
            ModeratorActionRequestEvent(
                action_id=action.id,
                moderator_id=action.moderator_id,
                approved_by=user_id,
            ),
            KAFKA_MODERATOR_ACTION_REQUESTS_TOPIC,
            db_sess,
        )
        return ActionResponse.from_model(action)

    async def reject(
        self,
        action_id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> ActionResponse:
        action = await self._get_owned_action(
            action_id, user_id, db_sess, lock=True
        )
        if action.status != ActionStatus.AWAITING_APPROVAL.value:
            raise ModeratorActionConflictException(
                "Action is not awaiting approval"
            )

        now = get_datetime()
        action.status = ActionStatus.REJECTED.value
        action.updated_at = now
        db_sess.add(
            ModeratorActionAudit(
                action_id=action.id,
                moderator_id=action.moderator_id,
                event=ActionAuditEvent.REJECTED.value,
                actor_user_id=user_id,
                data={},
            )
        )
        await db_sess.flush()
        return ActionResponse.from_model(action)

    async def insert_actions(
        self,
        events: list[ModeratorActionEvent],
        db_sess: AsyncSession,
    ) -> list[uuid.UUID]:
        if not events:
            return []

        rows = []
        for event in events:
            action_type = getattr(event.action.type, "value", event.action.type)
            platform = getattr(event.platform, "value", event.platform)
            status = getattr(event.status, "value", event.status)
            rows.append(
                {
                    "id": event.action_id,
                    "moderator_id": event.moderator_id,
                    "platform": str(platform),
                    "platform_user_id": event.platform_user_id,
                    "message_id": str(event.message_id),
                    "action_type": str(action_type),
                    "action_params": event.action.model_dump(mode="json"),
                    "context": event.context,
                    "status": str(status),
                    "reason": event.reason,
                    "error_msg": event.error_msg,
                    "execution_attempts": 0,
                    "created_at": event.timestamp,
                    "updated_at": event.timestamp,
                }
            )

        stmt = (
            pg_insert(ModeratorAction)
            .values(rows)
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(ModeratorAction.id)
        )
        inserted_ids = list((await db_sess.execute(stmt)).scalars().all())

        if inserted_ids:
            inserted = set(inserted_ids)
            events_by_id = {event.action_id: event for event in events}
            audit_rows = [
                {
                    "action_id": action_id,
                    "moderator_id": events_by_id[action_id].moderator_id,
                    "event": ActionAuditEvent.PROPOSED.value,
                    "data": {
                        "requires_approval": events_by_id[
                            action_id
                        ].requires_approval,
                        "status": str(
                            getattr(
                                events_by_id[action_id].status,
                                "value",
                                events_by_id[action_id].status,
                            )
                        ),
                    },
                    "created_at": get_datetime(),
                }
                for action_id in inserted
            ]
            await db_sess.execute(sa.insert(ModeratorActionAudit).values(audit_rows))

        return inserted_ids

    async def claim_for_execution(
        self,
        action_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        max_attempts: int = 3,
    ) -> ActionExecutionClaim | None:
        action = await db_sess.scalar(
            sa.select(ModeratorAction)
            .where(ModeratorAction.id == action_id)
            .with_for_update()
        )
        if action is None:
            return None

        if action.status in {
            ActionStatus.AWAITING_APPROVAL.value,
            ActionStatus.COMPLETED.value,
            ActionStatus.FAILED.value,
            ActionStatus.REJECTED.value,
        }:
            return None

        if (
            action.status == ActionStatus.EXECUTING.value
            and action.execution_attempts >= max_attempts
        ):
            now = get_datetime()
            action.status = ActionStatus.FAILED.value
            action.error_msg = "Maximum execution attempts reached"
            action.updated_at = now
            db_sess.add(
                ModeratorActionAudit(
                    action_id=action.id,
                    moderator_id=action.moderator_id,
                    event=ActionAuditEvent.FAILED.value,
                    data={
                        "attempts": action.execution_attempts,
                        "retryable": False,
                    },
                    error_msg=action.error_msg,
                )
            )
            await db_sess.flush()
            return None

        if action.status not in {
            ActionStatus.APPROVED.value,
            ActionStatus.EXECUTING.value,
        }:
            return None

        duplicate = await self._find_completed_duplicate(action, db_sess)
        if duplicate is not None:
            now = get_datetime()
            action.status = ActionStatus.COMPLETED.value
            action.executed_at = now
            action.error_msg = None
            action.updated_at = now
            db_sess.add(
                ModeratorActionAudit(
                    action_id=action.id,
                    moderator_id=action.moderator_id,
                    event=ActionAuditEvent.EXECUTED.value,
                    data={
                        "performed": False,
                        "already_performed": True,
                        "source": "db",
                        "duplicate_of": str(duplicate.id),
                    },
                )
            )
            await db_sess.flush()
            return None

        now = get_datetime()
        action.status = ActionStatus.EXECUTING.value
        action.execution_attempts += 1
        action.execution_started_at = now
        action.updated_at = now
        db_sess.add(
            ModeratorActionAudit(
                action_id=action.id,
                moderator_id=action.moderator_id,
                event=ActionAuditEvent.EXECUTION_STARTED.value,
                data={"attempt": action.execution_attempts},
            )
        )
        await db_sess.flush()
        return ActionExecutionClaim(
            action_id=action.id,
            moderator_id=action.moderator_id,
            platform=action.platform,
            platform_user_id=action.platform_user_id,
            message_id=action.message_id,
            action_type=action.action_type,
            action_params=action.action_params,
            context=action.context,
            attempts=action.execution_attempts,
        )

    async def _find_completed_duplicate(
        self,
        action: ModeratorAction,
        db_sess: AsyncSession,
    ) -> ModeratorAction | None:
        if action.action_type == "reply":
            if action.message_id is None:
                return None
            filter_column = ModeratorAction.message_id == action.message_id
        elif action.action_type in {"timeout", "kick", "ban"}:
            if action.platform_user_id is None:
                return None
            filter_column = (
                ModeratorAction.platform_user_id == action.platform_user_id
            )
        else:
            return None

        result = await db_sess.execute(
            sa.select(ModeratorAction)
            .where(
                ModeratorAction.id != action.id,
                ModeratorAction.moderator_id == action.moderator_id,
                ModeratorAction.platform == action.platform,
                ModeratorAction.action_type == action.action_type,
                ModeratorAction.status == ActionStatus.COMPLETED.value,
                filter_column,
            )
            .order_by(ModeratorAction.executed_at.desc())
        )
        candidates = list(result.scalars().all())
        now = get_datetime()
        for candidate in candidates:
            if action.action_type == "timeout":
                duration = int(candidate.action_params.get("duration", 0) or 0)
                executed_at = candidate.executed_at or candidate.created_at
                if duration > 0 and executed_at is not None:
                    if executed_at + timedelta(seconds=duration) > now:
                        return candidate
                continue
            return candidate
        return None

    async def record_execution_success(
        self,
        action_id: uuid.UUID,
        *,
        performed: bool,
        already_performed: bool,
        details: dict,
        db_sess: AsyncSession,
    ) -> None:
        action = await db_sess.scalar(
            sa.select(ModeratorAction)
            .where(ModeratorAction.id == action_id)
            .with_for_update()
        )
        if action is None:
            return
        now = get_datetime()
        action.status = ActionStatus.COMPLETED.value
        action.executed_at = now
        action.error_msg = None
        action.updated_at = now
        db_sess.add(
            ModeratorActionAudit(
                action_id=action.id,
                moderator_id=action.moderator_id,
                event=ActionAuditEvent.EXECUTED.value,
                data={
                    "performed": performed,
                    "already_performed": already_performed,
                    "details": details,
                },
            )
        )
        await db_sess.flush()

    async def record_execution_failure(
        self,
        action_id: uuid.UUID,
        *,
        error_msg: str,
        attempts: int,
        retryable: bool,
        db_sess: AsyncSession,
    ) -> None:
        action = await db_sess.scalar(
            sa.select(ModeratorAction)
            .where(ModeratorAction.id == action_id)
            .with_for_update()
        )
        if action is None:
            return
        now = get_datetime()
        action.status = ActionStatus.FAILED.value
        action.error_msg = error_msg
        action.updated_at = now
        db_sess.add(
            ModeratorActionAudit(
                action_id=action.id,
                moderator_id=action.moderator_id,
                event=ActionAuditEvent.FAILED.value,
                data={"attempts": attempts, "retryable": retryable},
                error_msg=error_msg,
            )
        )
        await db_sess.flush()
