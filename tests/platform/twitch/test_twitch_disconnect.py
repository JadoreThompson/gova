from datetime import timedelta

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa

from api.app import app
from api.deps import depends_jwt
from auth.event import (
    TwitchSubscriptionCancelRequestedEvent,
    parse_twitch_subscription_event,
)
from auth.model import PlatformToken
from config import KAFKA_TWITCH_EVENTS_TOPIC
from core.db.session import get_db_session
from event.model import EventOutbox
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform
from security.jwt.schema import JWTPayload


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


async def _create_token(user_id, **overrides) -> PlatformToken:
    values = {
        "user_id": user_id,
        "platform": ModeratorPlatform.TWITCH,
        "token": "access-1",
        "refresh_token": "refresh-1",
        "platform_user_id": "twitch-123",
        "platform_login": "twitch-user",
        "scopes": ["user:read:chat"],
        "expires_at": get_datetime() + timedelta(hours=1),
    }
    values.update(overrides)
    async with get_db_session() as db_sess:
        token = PlatformToken(**values)
        db_sess.add(token)
        await db_sess.flush()
        await db_sess.refresh(token)
        return token


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def cleanup_twitch_outbox():
    async def cleanup() -> None:
        async with get_db_session() as db_sess:
            await db_sess.execute(
                sa.delete(EventOutbox).where(
                    EventOutbox.topic == KAFKA_TWITCH_EVENTS_TOPIC
                )
            )
            await db_sess.commit()

    await cleanup()
    yield
    await cleanup()


@pytest.fixture
def override_jwt():
    def _apply(user_id):
        app.dependency_overrides[depends_jwt] = lambda: JWTPayload(
            sub=user_id, em="twitch@example.com", exp=9999999999
        )

    try:
        yield _apply
    finally:
        app.dependency_overrides.pop(depends_jwt, None)


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_twitch_connection_removes_token_and_emits_cancel_event(
    create_user, override_jwt
):
    user_id = create_user()
    token = await _create_token(user_id)
    override_jwt(user_id)

    async with _client() as client:
        response = await client.delete("/api/v1/twitch/me")

    assert response.status_code == 204
    async with get_db_session() as db_sess:
        stored = await db_sess.get(PlatformToken, token.id)
        outbox = await db_sess.scalar(
            sa.select(EventOutbox).where(
                EventOutbox.topic == KAFKA_TWITCH_EVENTS_TOPIC
            )
        )
    assert stored is None
    assert outbox is not None
    event = parse_twitch_subscription_event(outbox.payload)
    assert isinstance(event, TwitchSubscriptionCancelRequestedEvent)
    assert event.platform_token_id == token.id


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_twitch_connection_does_not_remove_other_users_token(
    create_user, override_jwt
):
    owner_id = create_user()
    other_id = create_user()
    owner_token = await _create_token(owner_id)
    other_token = await _create_token(other_id)
    override_jwt(owner_id)

    async with _client() as client:
        response = await client.delete("/api/v1/twitch/me")

    assert response.status_code == 204
    async with get_db_session() as db_sess:
        assert await db_sess.get(PlatformToken, owner_token.id) is None
        assert await db_sess.get(PlatformToken, other_token.id) is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_twitch_connection_returns_404_when_not_connected(
    create_user, override_jwt
):
    user_id = create_user()
    override_jwt(user_id)

    async with _client() as client:
        response = await client.delete("/api/v1/twitch/me")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Twitch account is not connected",
        "code": "PLATFORM_NOT_CONNECTED",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_twitch_connection_requires_authentication():
    async with _client() as client:
        response = await client.delete("/api/v1/twitch/me")

    assert response.status_code == 401
