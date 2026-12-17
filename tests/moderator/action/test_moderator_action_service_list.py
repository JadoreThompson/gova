import uuid

import pytest

from core.db.session import get_db_session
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
async def test_list_returns_only_the_moderators_actions(moderator_service, create_user):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    other = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    own = [make_discord_event(moderator.id) for _ in range(3)]
    await persist_events(service, *own, make_discord_event(other.id))

    async with get_db_session() as db_sess:
        actions, has_next = await service.list(moderator.id, user_id, db_sess)

    assert {a.id for a in actions} == {e.action.id for e in own}
    assert has_next is False


@pytest.mark.asyncio(loop_scope="session")
async def test_list_paginates_and_filters_by_status(moderator_service, create_user):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    events = [make_discord_event(moderator.id) for _ in range(3)]
    await persist_events(service, *events)
    await set_status(events[0].action.id, ModeratorActionStatus.AWAITING_APPROVAL)

    async with get_db_session() as db_sess:
        page, has_next = await service.list(moderator.id, user_id, db_sess, limit=2)
        awaiting, _ = await service.list(
            moderator.id,
            user_id,
            db_sess,
            status=ModeratorActionStatus.AWAITING_APPROVAL,
        )

    assert len(page) == 2
    assert has_next is True
    assert [a.id for a in awaiting] == [events[0].action.id]


@pytest.mark.asyncio(loop_scope="session")
async def test_list_raises_for_moderator_of_another_user(moderator_service, create_user):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )

    with pytest.raises(ModeratorNotFoundException):
        async with get_db_session() as db_sess:
            await make_action_service(moderator_service).list(
                moderator.id, uuid.uuid4(), db_sess
            )
