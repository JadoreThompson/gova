import uuid
from datetime import UTC, datetime, timedelta

import pytest

from core.db.session import get_db_session
from moderator.enums import ModeratorActionStatus, ModeratorPlatform
from moderator.exception import ModeratorNotFoundException

from .util import (
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
    set_created_at,
    set_status,
)

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


@pytest.mark.asyncio(loop_scope="session")
async def test_daily_stats_groups_the_past_week_by_day_and_status(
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
    events = [make_discord_event(moderator.id) for _ in range(6)]
    await persist_events(service, *events, make_discord_event(other.id))

    await set_created_at(events[0].action.id, datetime(2026, 12, 18, 1, tzinfo=UTC))
    await set_created_at(events[1].action.id, datetime(2026, 12, 18, 23, tzinfo=UTC))
    await set_created_at(events[2].action.id, datetime(2026, 12, 17, 8, tzinfo=UTC))
    await set_created_at(events[3].action.id, datetime(2026, 12, 12, 0, tzinfo=UTC))
    await set_created_at(events[4].action.id, datetime(2026, 12, 11, 23, tzinfo=UTC))
    await set_created_at(events[5].action.id, datetime(2026, 12, 19, 0, tzinfo=UTC))
    await set_status(events[0].action.id, ModeratorActionStatus.COMPLETE)
    await set_status(events[1].action.id, ModeratorActionStatus.FAILED)
    await set_status(events[2].action.id, ModeratorActionStatus.AWAITING_APPROVAL)
    await set_status(events[3].action.id, ModeratorActionStatus.COMPLETE)

    async with get_db_session() as db_sess:
        stats = await service.daily_stats(
            moderator.id, user_id, db_sess, now=NOW
        )

    assert [point.date.isoformat() for point in stats] == [
        (NOW.date() - timedelta(days=offset)).isoformat()
        for offset in range(6, -1, -1)
    ]
    by_date = {point.date.isoformat(): point for point in stats}
    today = by_date["2026-12-18"]
    yesterday = by_date["2026-12-17"]
    start = by_date["2026-12-12"]

    assert today.total == 2
    assert today.by_status["complete"] == 1
    assert today.by_status["failed"] == 1
    assert yesterday.total == 1
    assert yesterday.by_status["awaiting_approval"] == 1
    assert start.total == 1
    assert start.by_status["complete"] == 1
    assert by_date["2026-12-13"].total == 0
    assert "2026-12-11" not in by_date
    assert "2026-12-19" not in by_date


@pytest.mark.asyncio(loop_scope="session")
async def test_daily_stats_returns_a_zeroed_week_for_empty_moderator(
    moderator_service, create_user
):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )

    async with get_db_session() as db_sess:
        stats = await make_action_service(moderator_service).daily_stats(
            moderator.id, user_id, db_sess, now=NOW
        )

    assert len(stats) == 7
    assert all(point.total == 0 for point in stats)
    assert set(stats[0].by_status) == {
        status.value for status in ModeratorActionStatus
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_daily_stats_validates_days(moderator_service, create_user):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )

    with pytest.raises(ValueError):
        async with get_db_session() as db_sess:
            await make_action_service(moderator_service).daily_stats(
                moderator.id, uuid.uuid4(), db_sess, days=0
            )


@pytest.mark.asyncio(loop_scope="session")
async def test_daily_stats_rejects_moderator_of_another_user(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )

    with pytest.raises(ModeratorNotFoundException):
        async with get_db_session() as db_sess:
            await make_action_service(moderator_service).daily_stats(
                moderator.id, uuid.uuid4(), db_sess, now=NOW
            )
