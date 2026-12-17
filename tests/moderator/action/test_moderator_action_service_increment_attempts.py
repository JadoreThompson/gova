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
async def test_increment_attempts_counts_each_call_per_action(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    first = make_discord_event(moderator.id)
    second = make_discord_event(moderator.id)
    await persist_events(service, first, second)

    async with get_db_session() as db_sess:
        await service.increment_attempts([first.action.id], db_sess)
    async with get_db_session() as db_sess:
        totals = await service.increment_attempts(
            [first.action.id, second.action.id, first.action.id], db_sess
        )

    assert totals == {first.action.id: 2, second.action.id: 1}


@pytest.mark.asyncio(loop_scope="session")
async def test_increment_attempts_returns_empty_for_no_ids(moderator_service):
    async with get_db_session() as db_sess:
        assert await make_action_service(moderator_service).increment_attempts([], db_sess) == {}
