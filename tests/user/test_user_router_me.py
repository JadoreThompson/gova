from datetime import timedelta

import httpx
import pytest

from api.app import app
from api.deps import (
    depends_jwt,
    get_discord_auth_service,
    get_twitch_auth_service,
)
from auth.model import PlatformToken
from core.db.session import get_db_session
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform
from security.jwt.schema import JWTPayload
from tests.platform.discord.util import (
    create_discord_token,
    make_discord_service,
)
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession
from auth.service.twitch.auth import TwitchAuthService


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


async def _create_twitch_token(user_id) -> PlatformToken:
    async with get_db_session() as db_sess:
        token = PlatformToken(
            user_id=user_id,
            platform=ModeratorPlatform.TWITCH,
            token="twitch-access",
            refresh_token="twitch-refresh",
            platform_user_id="twitch-123",
            platform_login="twitch-user",
            scopes=["user:read:chat"],
            expires_at=get_datetime() + timedelta(hours=1),
        )
        db_sess.add(token)
        await db_sess.flush()
        await db_sess.refresh(token)
        return token


def _make_twitch_service(handler) -> TwitchAuthService:
    return TwitchAuthService(
        client_id="test-twitch-client",
        client_secret="test-twitch-secret",
        redirect_uri="https://example.com/auth/twitch/callback",
        session=FakeSession(handler),
    )


def _discord_handler(method, url, kwargs):
    return FakeResponse(
        json_data={
            "id": "123456789",
            "username": "discord-user",
            "avatar": "avatar-hash",
        }
    )


def _twitch_handler(method, url, kwargs):
    return FakeResponse(
        json_data={
            "data": [
                {
                    "id": "twitch-123",
                    "login": "twitch-user",
                    "display_name": "Twitch User",
                    "profile_image_url": "https://example.com/avatar.png",
                }
            ]
        }
    )


@pytest.fixture
def override_dependencies():
    def _apply(user_id, *, discord_service=None, twitch_service=None):
        app.dependency_overrides[depends_jwt] = lambda: JWTPayload(
            sub=user_id, em="user@example.com", exp=9999999999
        )
        if discord_service is not None:
            app.dependency_overrides[get_discord_auth_service] = (
                lambda: discord_service
            )
        if twitch_service is not None:
            app.dependency_overrides[get_twitch_auth_service] = (
                lambda: twitch_service
            )

    try:
        yield _apply
    finally:
        app.dependency_overrides.pop(depends_jwt, None)
        app.dependency_overrides.pop(get_discord_auth_service, None)
        app.dependency_overrides.pop(get_twitch_auth_service, None)


@pytest.mark.asyncio(loop_scope="session")
async def test_me_returns_empty_connections_without_tokens(
    create_user, override_dependencies
):
    user_id = create_user()
    override_dependencies(user_id)

    async with _client() as client:
        response = await client.get("/api/v1/me")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(user_id)
    assert body["connections"] == []
    assert "verified_at" not in body


@pytest.mark.asyncio(loop_scope="session")
async def test_me_returns_live_fetched_connections(
    create_user, override_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id)
    await _create_twitch_token(user_id)
    calls: list[str] = []

    def discord_handler(method, url, kwargs):
        calls.append("discord")
        return _discord_handler(method, url, kwargs)

    def twitch_handler(method, url, kwargs):
        calls.append("twitch")
        return _twitch_handler(method, url, kwargs)

    override_dependencies(
        user_id,
        discord_service=make_discord_service(discord_handler),
        twitch_service=_make_twitch_service(twitch_handler),
    )

    async with _client() as client:
        response = await client.get("/api/v1/me")

    assert response.status_code == 200
    assert sorted(calls) == ["discord", "twitch"]
    body = response.json()
    assert "verified_at" not in body
    connections = {item["platform"]: item for item in body["connections"]}
    assert connections == {
        "discord": {
            "platform": "discord",
            "platform_user_id": "123456789",
            "avatar": (
                "https://cdn.discordapp.com/avatars/123456789/"
                "avatar-hash.png?size=128"
            ),
            "username": "discord-user",
        },
        "twitch": {
            "platform": "twitch",
            "platform_user_id": "twitch-123",
            "avatar": "https://example.com/avatar.png",
            "username": "twitch-user",
        },
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_me_skips_connection_when_platform_fetch_fails(
    create_user, override_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id)
    await _create_twitch_token(user_id)

    def failing_discord_handler(method, url, kwargs):
        return FakeResponse(500, json_data={"message": "boom"})

    override_dependencies(
        user_id,
        discord_service=make_discord_service(failing_discord_handler),
        twitch_service=_make_twitch_service(_twitch_handler),
    )

    async with _client() as client:
        response = await client.get("/api/v1/me")

    assert response.status_code == 200
    connections = response.json()["connections"]
    assert [item["platform"] for item in connections] == ["twitch"]


@pytest.mark.asyncio(loop_scope="session")
async def test_me_requires_authentication():
    async with _client() as client:
        response = await client.get("/api/v1/me")

    assert response.status_code == 401
