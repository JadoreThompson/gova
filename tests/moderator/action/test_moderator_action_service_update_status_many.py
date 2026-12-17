import pytest

from core.db.session import get_db_session
from moderator.enums import ModeratorActionStatus as Status, ModeratorPlatform

from .util import (
    get_row,
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
    set_status,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_update_status_many_moves_matching_actions_in_one_call(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    pending = make_discord_event(moderator.id)
    approved = make_discord_event(moderator.id)
    await persist_events(service, pending, approved)
    await set_status(approved.action.id, Status.APPROVED)

    async with get_db_session() as db_sess:
        updated = await service.update_status_many(
            [pending.action.id, approved.action.id],
            Status.COMPLETE,
            db_sess,
            from_statuses=[Status.PENDING, Status.APPROVED],
        )

    assert updated == {pending.action.id, approved.action.id}
    assert (await get_row(pending.action.id)).status == Status.COMPLETE
    assert (await get_row(approved.action.id)).status == Status.COMPLETE


@pytest.mark.asyncio(loop_scope="session")
async def test_update_status_many_leaves_other_states_untouched(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    rejected = make_discord_event(moderator.id)
    await persist_events(service, rejected)
    await set_status(rejected.action.id, Status.REJECTED)

    async with get_db_session() as db_sess:
        updated = await service.update_status_many(
            [rejected.action.id],
            Status.COMPLETE,
            db_sess,
            from_statuses=[Status.PENDING, Status.APPROVED],
        )

    assert updated == set()
    assert (await get_row(rejected.action.id)).status == Status.REJECTED


@pytest.mark.asyncio(loop_scope="session")
async def test_update_status_many_returns_empty_for_no_ids(moderator_service):
    async with get_db_session() as db_sess:
        updated = await make_action_service(moderator_service).update_status_many(
            [], Status.COMPLETE, db_sess, from_statuses=[Status.PENDING]
        )
    assert updated == set()
