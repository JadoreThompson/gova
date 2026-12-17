import uuid

import pytest

from core.db.session import get_db_session
from moderator.action.base import SYSTEM_REQUESTER
from moderator.enums import ModeratorActionAuditEvent as AuditEvent
from moderator.schema import ModeratorActionAuditLogCreate

from .util import make_audit_service


async def _record(action_id, *events):
    async with get_db_session() as db_sess:
        await make_audit_service().record_many(
            [
                ModeratorActionAuditLogCreate(
                    action_id=action_id,
                    moderator_id=uuid.uuid4(),
                    event=event,
                    requester=SYSTEM_REQUESTER,
                )
                for event in events
            ],
            db_sess,
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_find_performed_returns_actions_with_a_success_entry():
    performed, already, failed_only, approved_only = (uuid.uuid4() for _ in range(4))
    await _record(performed, AuditEvent.EXECUTION_FAILED, AuditEvent.PERFORMED)
    await _record(already, AuditEvent.ALREADY_PERFORMED)
    await _record(failed_only, AuditEvent.EXECUTION_FAILED, AuditEvent.FAILED)
    await _record(approved_only, AuditEvent.APPROVED)

    async with get_db_session() as db_sess:
        found = await make_audit_service().find_performed(
            [performed, already, failed_only, approved_only, uuid.uuid4()], db_sess
        )

    assert found == {performed, already}


@pytest.mark.asyncio(loop_scope="session")
async def test_find_performed_returns_empty_for_no_ids():
    async with get_db_session() as db_sess:
        assert await make_audit_service().find_performed([], db_sess) == set()
