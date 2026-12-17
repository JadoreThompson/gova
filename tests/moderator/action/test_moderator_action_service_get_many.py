import uuid

import pytest

from core.db.session import get_db_session
from moderator.enums import ModeratorPlatform

from .util import (
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_get_many_returns_existing_actions_by_id(moderator_service, create_user):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    event = make_discord_event(moderator.id)
    await persist_events(service, event)
    missing = uuid.uuid4()

    async with get_db_session() as db_sess:
        actions = await service.get_many([event.action.id, missing], db_sess)

    assert set(actions) == {event.action.id}
    assert actions[event.action.id].moderator_id == moderator.id


@pytest.mark.asyncio(loop_scope="session")
async def test_get_many_returns_empty_for_no_ids(moderator_service):
    async with get_db_session() as db_sess:
        assert await make_action_service(moderator_service).get_many([], db_sess) == {}
