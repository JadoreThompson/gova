from unittest.mock import AsyncMock

import pytest

from core.db.session import get_db_session
from event.publisher import EventPublisher
from moderator.action.enums import ActionStatus
from moderator.action.service import ModeratorActionService
from tests.moderator.action_util import create_action
from tests.moderator.util import make_create


@pytest.mark.asyncio(loop_scope="session")
async def test_list_returns_moderator_actions_filtered_by_status(
    moderator_service, create_user
):
    user_id = create_user()
    async with get_db_session() as db_sess:
        moderator = await moderator_service.create(make_create(), user_id, db_sess)
        await db_sess.flush()
        moderator_id = moderator.id
    await create_action(moderator_id, status=ActionStatus.AWAITING_APPROVAL)
    completed_id = await create_action(moderator_id, status=ActionStatus.COMPLETED)
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))

    async with get_db_session() as db_sess:
        actions, has_next = await service.list(
            moderator_id,
            user_id,
            db_sess,
            statuses=[ActionStatus.COMPLETED],
        )

    assert has_next is False
    assert [action.action_id for action in actions] == [completed_id]


@pytest.mark.asyncio(loop_scope="session")
async def test_list_hides_executing_status(moderator_service, create_user):
    user_id = create_user()
    async with get_db_session() as db_sess:
        moderator = await moderator_service.create(make_create(), user_id, db_sess)
        await db_sess.flush()
        moderator_id = moderator.id
    action_id = await create_action(moderator_id, status=ActionStatus.EXECUTING)
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))

    async with get_db_session() as db_sess:
        actions, _ = await service.list(
            moderator_id,
            user_id,
            db_sess,
            statuses=[ActionStatus.APPROVED],
        )

    assert [action.action_id for action in actions] == [action_id]
    assert actions[0].status == ActionStatus.APPROVED
