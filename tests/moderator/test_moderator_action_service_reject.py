from unittest.mock import AsyncMock

import pytest

from core.db.session import get_db_session
from event.publisher import EventPublisher
from moderator.action.enums import ActionStatus
from moderator.action.service import ModeratorActionService
from moderator.exception import ModeratorActionConflictException
from tests.moderator.action_util import create_action
from tests.moderator.util import make_create


@pytest.mark.asyncio(loop_scope="session")
async def test_reject_moves_action_to_rejected(moderator_service, create_user):
    user_id = create_user()
    async with get_db_session() as db_sess:
        moderator = await moderator_service.create(make_create(), user_id, db_sess)
        await db_sess.flush()
        moderator_id = moderator.id
    action_id = await create_action(moderator_id)
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))

    async with get_db_session() as db_sess:
        response = await service.reject(action_id, user_id, db_sess)

    assert response.status == ActionStatus.REJECTED


@pytest.mark.asyncio(loop_scope="session")
async def test_reject_rejects_non_pending_action(moderator_service, create_user):
    user_id = create_user()
    async with get_db_session() as db_sess:
        moderator = await moderator_service.create(make_create(), user_id, db_sess)
        await db_sess.flush()
        moderator_id = moderator.id
    action_id = await create_action(moderator_id, status=ActionStatus.COMPLETED)
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))

    with pytest.raises(ModeratorActionConflictException):
        async with get_db_session() as db_sess:
            await service.reject(action_id, user_id, db_sess)
