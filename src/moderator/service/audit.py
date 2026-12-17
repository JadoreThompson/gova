import uuid
from collections.abc import Iterable, Sequence

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from lib.util import get_datetime
from moderator.enums import ModeratorActionAuditEvent
from moderator.model import ModeratorActionAuditLog
from moderator.schema import (
    ModeratorActionAuditLogCreate,
    ModeratorActionAuditLogResponse,
)

# Audit events proving an action's operation has been carried out on the
# platform, whether by the latest attempt or an earlier one.
PERFORMED_AUDIT_EVENTS = (
    ModeratorActionAuditEvent.PERFORMED,
    ModeratorActionAuditEvent.ALREADY_PERFORMED,
)


class ModeratorActionAuditService:
    """Append-only audit trail for moderator actions.

    Independent of action state persistence: it never reads or writes
    ``moderator_actions``, and records requesters as given without looking
    them up, since they are either a validated JWT subject or ``"system"``.
    """

    async def record(
        self, entry: ModeratorActionAuditLogCreate, db_sess: AsyncSession
    ) -> None:
        await self.record_many([entry], db_sess)

    async def record_many(
        self,
        entries: Sequence[ModeratorActionAuditLogCreate],
        db_sess: AsyncSession,
    ) -> None:
        if not entries:
            return

        now = get_datetime()
        await db_sess.execute(
            sa.insert(ModeratorActionAuditLog),
            [
                {"id": uuid.uuid4(), "created_at": now, **entry.model_dump()}
                for entry in entries
            ],
        )

    async def find_performed(
        self, action_ids: Iterable[uuid.UUID], db_sess: AsyncSession
    ) -> set[uuid.UUID]:
        """Returns the ids, among ``action_ids``, already performed on the platform."""
        ids = list(set(action_ids))
        if not ids:
            return set()

        result = await db_sess.scalars(
            sa.select(ModeratorActionAuditLog.action_id)
            .where(
                ModeratorActionAuditLog.action_id.in_(ids),
                ModeratorActionAuditLog.event.in_(PERFORMED_AUDIT_EVENTS),
            )
            .distinct()
        )
        return set(result.all())

    async def list_for_action(
        self, action_id: uuid.UUID, db_sess: AsyncSession
    ) -> list[ModeratorActionAuditLogResponse]:
        result = await db_sess.scalars(
            sa.select(ModeratorActionAuditLog)
            .where(ModeratorActionAuditLog.action_id == action_id)
            .order_by(ModeratorActionAuditLog.created_at, ModeratorActionAuditLog.id)
        )
        return [ModeratorActionAuditLogResponse.from_model(log) for log in result]
