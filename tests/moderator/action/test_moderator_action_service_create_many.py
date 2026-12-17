import uuid

import pytest

from core.db.session import get_db_session
from moderator.action.base import SYSTEM_REQUESTER
from moderator.enums import ModeratorActionStatus, ModeratorPlatform

from .util import (
    CHANNEL_ID,
    GUILD_ID,
    MESSAGE_ID,
    get_row,
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
    set_status,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_create_many_persists_pending_rows_with_params_and_context(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    event = make_discord_event(moderator.id, requires_approval=True)

    async with get_db_session() as db_sess:
        kept = await service.create_many([event], db_sess)

    assert kept == [event]
    row = await get_row(event.action.id)
    assert row.moderator_id == moderator.id
    assert row.platform == ModeratorPlatform.DISCORD
    assert row.type == "kick"
    assert row.status == ModeratorActionStatus.PENDING
    assert row.requires_approval is True
    assert row.requester == SYSTEM_REQUESTER
    assert row.attempts == 0
    assert row.params == event.action.model_dump(mode="json")
    assert row.context == {
        "guild_id": GUILD_ID,
        "channel_id": CHANNEL_ID,
        "message_id": MESSAGE_ID,
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_create_many_never_resets_an_existing_action(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    event = make_discord_event(moderator.id)
    await persist_events(service, event)
    await set_status(event.action.id, ModeratorActionStatus.COMPLETE)

    # Redelivery, including a duplicate within the same batch.
    await persist_events(service, event, event)

    row = await get_row(event.action.id)
    assert row.status == ModeratorActionStatus.COMPLETE


@pytest.mark.asyncio(loop_scope="session")
async def test_create_many_drops_events_for_missing_moderators(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    kept_event = make_discord_event(moderator.id)
    orphan = make_discord_event(uuid.uuid4())

    async with get_db_session() as db_sess:
        kept = await service.create_many([kept_event, orphan], db_sess)

    assert kept == [kept_event]
    assert await get_row(orphan.action.id) is None
    assert await get_row(kept_event.action.id) is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_create_many_returns_empty_for_no_events(moderator_service):
    async with get_db_session() as db_sess:
        assert await make_action_service(moderator_service).create_many([], db_sess) == []
