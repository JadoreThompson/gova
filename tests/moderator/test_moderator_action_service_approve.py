import uuid
from unittest.mock import AsyncMock

import pytest
import sqlalchemy as sa

from config import KAFKA_MODERATOR_ACTION_REQUESTS_TOPIC
from core.db.session import get_db_session
from event.publisher import EventPublisher
from moderator.action.enums import ActionAuditEvent, ActionStatus
from moderator.action.model import ModeratorAction, ModeratorActionAudit
from moderator.action.service import ModeratorActionService
from moderator.event import ModeratorActionRequestEvent
from moderator.exception import (
    ModeratorActionConflictException,
    ModeratorActionNotFoundException,
)
from tests.moderator.action_util import create_action
from tests.moderator.util import make_create


async def _setup(moderator_service, create_user):
    user_id = create_user()
    async with get_db_session() as db_sess:
        moderator = await moderator_service.create(make_create(), user_id, db_sess)
        await db_sess.flush()
        moderator_id = moderator.id
    action_id = await create_action(moderator_id)
    return user_id, action_id


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_moves_action_to_approved_and_publishes_request(
    moderator_service, create_user
):
    user_id, action_id = await _setup(moderator_service, create_user)
    publisher = AsyncMock(spec=EventPublisher)
    service = ModeratorActionService(publisher)

    async with get_db_session() as db_sess:
        response = await service.approve(action_id, user_id, db_sess)

    assert response.status == ActionStatus.APPROVED
    assert response.action_id == action_id

    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, action_id)
        assert action.status == ActionStatus.APPROVED.value
        assert action.approved_by == user_id
        assert action.approved_at is not None
        audits = list(
            (
                await db_sess.execute(
                    sa.select(ModeratorActionAudit).where(
                        ModeratorActionAudit.action_id == action_id
                    )
                )
            )
            .scalars()
            .all()
        )
        assert [audit.event for audit in audits] == [ActionAuditEvent.APPROVED.value]

    event, topic, published_db_sess = publisher.publish.await_args.args
    assert isinstance(event, ModeratorActionRequestEvent)
    assert event.action_id == action_id
    assert event.approved_by == user_id
    assert topic == KAFKA_MODERATOR_ACTION_REQUESTS_TOPIC
    assert isinstance(published_db_sess, object)


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_rejects_already_approved_action(
    moderator_service, create_user
):
    user_id, action_id = await _setup(moderator_service, create_user)
    publisher = AsyncMock(spec=EventPublisher)
    service = ModeratorActionService(publisher)

    async with get_db_session() as db_sess:
        await service.approve(action_id, user_id, db_sess)

    with pytest.raises(ModeratorActionConflictException):
        async with get_db_session() as db_sess:
            await service.approve(action_id, user_id, db_sess)


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_raises_for_unowned_action(moderator_service, create_user):
    _, action_id = await _setup(moderator_service, create_user)
    other_user = create_user()
    publisher = AsyncMock(spec=EventPublisher)
    service = ModeratorActionService(publisher)

    with pytest.raises(ModeratorActionNotFoundException):
        async with get_db_session() as db_sess:
            await service.approve(action_id, other_user, db_sess)

    publisher.publish.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_raises_when_action_missing():
    publisher = AsyncMock(spec=EventPublisher)
    service = ModeratorActionService(publisher)

    with pytest.raises(ModeratorActionNotFoundException):
        async with get_db_session() as db_sess:
            await service.approve(uuid.uuid4(), uuid.uuid4(), db_sess)
