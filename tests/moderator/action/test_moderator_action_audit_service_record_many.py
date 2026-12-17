import uuid

import pytest
import sqlalchemy as sa

from core.db.session import get_db_session
from moderator.action.base import SYSTEM_REQUESTER
from moderator.enums import ModeratorActionAuditEvent
from moderator.model import ModeratorActionAuditLog
from moderator.schema import ModeratorActionAuditLogCreate

from .util import make_audit_service


def _entry(action_id, event, requester=SYSTEM_REQUESTER, **kw):
    return ModeratorActionAuditLogCreate(
        action_id=action_id,
        moderator_id=uuid.uuid4(),
        event=event,
        requester=requester,
        **kw,
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_record_many_inserts_all_entries(create_user):
    action_id = uuid.uuid4()
    user_id = str(create_user())
    service = make_audit_service()

    async with get_db_session() as db_sess:
        await service.record_many(
            [
                _entry(action_id, ModeratorActionAuditEvent.APPROVED, user_id),
                _entry(
                    action_id,
                    ModeratorActionAuditEvent.EXECUTION_FAILED,
                    attempt=1,
                    detail="boom",
                ),
            ],
            db_sess,
        )

    async with get_db_session() as db_sess:
        logs = await service.list_for_action(action_id, db_sess)

    assert {(log.event, log.requester, log.attempt, log.detail) for log in logs} == {
        (ModeratorActionAuditEvent.APPROVED, user_id, None, None),
        (ModeratorActionAuditEvent.EXECUTION_FAILED, SYSTEM_REQUESTER, 1, "boom"),
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_record_accepts_requesters_without_a_user_row():
    # Neither the action nor the requester needs to exist: the audit log
    # stores the requester as given, without looking the user up.
    action_id = uuid.uuid4()
    requester = str(uuid.uuid4())

    async with get_db_session() as db_sess:
        await make_audit_service().record(
            _entry(action_id, ModeratorActionAuditEvent.REJECTED, requester), db_sess
        )

    async with get_db_session() as db_sess:
        stored = await db_sess.scalar(
            sa.select(ModeratorActionAuditLog.requester).where(
                ModeratorActionAuditLog.action_id == action_id
            )
        )
    assert stored == requester


@pytest.mark.asyncio(loop_scope="session")
async def test_record_many_ignores_empty_input():
    async with get_db_session() as db_sess:
        await make_audit_service().record_many([], db_sess)
