import uuid

import pytest

from core.db.session import get_db_session
from moderator.action.discord import DiscordKickAction, DiscordReplyAction
from moderator.enums import ModeratorActionStatus, ModeratorPlatform
from moderator.exception import ModeratorNotFoundException

from .util import (
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
    set_status,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_stats_counts_only_the_moderators_actions_by_status_and_type(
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
    own = [
        make_discord_event(moderator.id),
        make_discord_event(
            moderator.id, action=DiscordReplyAction(content="Be nice.")
        ),
        make_discord_event(
            moderator.id, action=DiscordReplyAction(content="Be nice.")
        ),
        make_discord_event(moderator.id, action=DiscordKickAction(user_id=99)),
    ]
    await persist_events(service, *own, make_discord_event(other.id))
    await set_status(own[0].action.id, ModeratorActionStatus.COMPLETE)
    await set_status(own[1].action.id, ModeratorActionStatus.COMPLETE)
    await set_status(own[2].action.id, ModeratorActionStatus.FAILED)
    await set_status(own[3].action.id, ModeratorActionStatus.AWAITING_APPROVAL)

    async with get_db_session() as db_sess:
        stats = await service.stats(moderator.id, user_id, db_sess)

    assert stats.total == 4
    assert stats.by_type == {"kick": 2, "reply": 2}
    assert stats.by_status == {
        "pending": 0,
        "awaiting_approval": 1,
        "approved": 0,
        "rejected": 0,
        "complete": 2,
        "failed": 1,
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_stats_returns_zeroed_status_counts_for_empty_moderator(
    moderator_service, create_user
):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )

    async with get_db_session() as db_sess:
        stats = await make_action_service(moderator_service).stats(
            moderator.id, user_id, db_sess
        )

    assert stats.total == 0
    assert stats.by_type == {}
    assert set(stats.by_status) == {status.value for status in ModeratorActionStatus}
    assert set(stats.by_status.values()) == {0}


@pytest.mark.asyncio(loop_scope="session")
async def test_stats_rejects_moderator_of_another_user(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )

    with pytest.raises(ModeratorNotFoundException):
        async with get_db_session() as db_sess:
            await make_action_service(moderator_service).stats(
                moderator.id, uuid.uuid4(), db_sess
            )
