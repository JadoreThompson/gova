import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from api.app import app
from api.deps import get_jwt_service
from config import JWT_COOKIE_ALIAS
from core.db.session import get_db_session
from lib.util import get_datetime
from moderator.action.discord import DiscordReplyAction
from moderator.enums import ModeratorActionStatus, ModeratorPlatform
from user.model import User

from .util import (
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
    set_created_at,
    set_status,
)


async def _token(user_id: uuid.UUID) -> str:
    async with get_db_session() as db_sess:
        user = await db_sess.get(User, user_id)
        return await get_jwt_service().set_token(
            SimpleNamespace(id=user.id, email=user.email), db_sess
        )


async def _client(user_id: uuid.UUID | None = None) -> httpx.AsyncClient:
    cookies = {JWT_COOKIE_ALIAS: await _token(user_id)} if user_id else None
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        cookies=cookies,
    )


def _url(moderator_id, suffix=""):
    return f"/api/v1/moderators/{moderator_id}{suffix}"


@pytest.mark.asyncio(loop_scope="session")
async def test_action_stats_returns_counts_by_status_and_type(
    moderator_service, create_user
):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    events = [
        make_discord_event(moderator.id),
        make_discord_event(
            moderator.id, action=DiscordReplyAction(content="Be nice.")
        ),
        make_discord_event(
            moderator.id, action=DiscordReplyAction(content="Be nice.")
        ),
    ]
    await persist_events(service, *events)
    await set_status(events[0].action.id, ModeratorActionStatus.COMPLETE)
    await set_status(events[1].action.id, ModeratorActionStatus.COMPLETE)
    await set_status(events[2].action.id, ModeratorActionStatus.FAILED)

    async with await _client(user_id) as client:
        rsp = await client.get(_url(moderator.id, "/actions/stats"))

    assert rsp.status_code == 200
    body = rsp.json()
    assert body["total"] == 3
    assert body["by_type"] == {"kick": 1, "reply": 2}
    assert body["by_status"]["complete"] == 2
    assert body["by_status"]["failed"] == 1
    assert body["by_status"]["awaiting_approval"] == 0


@pytest.mark.asyncio(loop_scope="session")
async def test_action_daily_stats_returns_the_past_week_by_status(
    moderator_service, create_user
):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    service = make_action_service(moderator_service)
    events = [make_discord_event(moderator.id) for _ in range(2)]
    await persist_events(service, *events)
    today = get_datetime().astimezone(UTC).date()
    await set_created_at(
        events[0].action.id, datetime.combine(today, datetime.min.time(), tzinfo=UTC)
    )
    await set_created_at(
        events[1].action.id,
        datetime.combine(today - timedelta(days=1), datetime.min.time(), tzinfo=UTC),
    )
    await set_status(events[0].action.id, ModeratorActionStatus.COMPLETE)
    await set_status(events[1].action.id, ModeratorActionStatus.REJECTED)

    async with await _client(user_id) as client:
        rsp = await client.get(_url(moderator.id, "/actions/stats/daily"))

    assert rsp.status_code == 200
    body = rsp.json()
    assert body["page"] == 1
    assert body["size"] == 7
    assert body["has_next"] is False
    points = body["data"]
    assert [point["date"] for point in points] == [
        (today - timedelta(days=offset)).isoformat()
        for offset in range(6, -1, -1)
    ]
    assert points[-1]["total"] == 1
    assert points[-1]["by_status"]["complete"] == 1
    assert points[-2]["total"] == 1
    assert points[-2]["by_status"]["rejected"] == 1
    assert points[0]["total"] == 0


@pytest.mark.asyncio(loop_scope="session")
async def test_action_stats_endpoints_require_ownership(
    moderator_service, create_user
):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )

    async with await _client(create_user()) as other_client:
        stats = await other_client.get(_url(moderator.id, "/actions/stats"))
        daily = await other_client.get(_url(moderator.id, "/actions/stats/daily"))

    assert (stats.status_code, daily.status_code) == (404, 404)


@pytest.mark.asyncio(loop_scope="session")
async def test_action_stats_endpoints_require_authentication(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )

    async with await _client() as client:
        stats = await client.get(_url(moderator.id, "/actions/stats"))
        daily = await client.get(_url(moderator.id, "/actions/stats/daily"))

    assert (stats.status_code, daily.status_code) == (401, 401)
