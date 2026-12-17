import uuid

import pytest

from core.db.session import get_db_session
from moderator.enums import ModeratorPlatform
from moderator.exception import (
    ModeratorActionNotFoundException,
    ModeratorNotFoundException,
)

from .util import (
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_get_returns_the_action(moderator_service, create_user):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    event = make_discord_event(moderator.id)
    await persist_events(service, event)

    async with get_db_session() as db_sess:
        action = await service.get(moderator.id, event.action.id, user_id, db_sess)

    assert action.id == event.action.id
    assert action.context == event.execution_context()
    assert action.audit_logs == []


@pytest.mark.asyncio(loop_scope="session")
async def test_get_raises_for_action_of_another_moderator(
    moderator_service, create_user
):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    other = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    event = make_discord_event(other.id)
    await persist_events(service, event)

    with pytest.raises(ModeratorActionNotFoundException):
        async with get_db_session() as db_sess:
            await service.get(moderator.id, event.action.id, user_id, db_sess)


@pytest.mark.asyncio(loop_scope="session")
async def test_get_raises_for_moderator_of_another_user(moderator_service, create_user):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    event = make_discord_event(moderator.id)
    await persist_events(service, event)

    with pytest.raises(ModeratorNotFoundException):
        async with get_db_session() as db_sess:
            await service.get(moderator.id, event.action.id, uuid.uuid4(), db_sess)
