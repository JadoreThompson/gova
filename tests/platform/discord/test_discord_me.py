from datetime import timedelta

import httpx
import pytest

from api.app import app
from api.deps import depends_jwt, get_discord_auth_service
from auth.model import PlatformToken
from core.db.session import get_db_session
from lib.util import get_datetime
from security.jwt.schema import JWTPayload
from tests.twitch.aiohttp_fake import FakeResponse

from .util import create_discord_token, make_discord_service


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


def _profile(**overrides) -> dict:
    values = {
        "id": "123456789",
        "username": "discord-user",
        "global_name": "Discord User",
        "discriminator": "0",
        "avatar": "avatar-hash",
    }
    values.update(overrides)
    return values


@pytest.fixture
def override_discord_dependencies():
    def _apply(user_id, service):
        app.dependency_overrides[depends_jwt] = lambda: JWTPayload(
            sub=user_id, em="discord@example.com", exp=9999999999
        )
        app.dependency_overrides[get_discord_auth_service] = lambda: service

    try:
        yield _apply
    finally:
        app.dependency_overrides.pop(depends_jwt, None)
        app.dependency_overrides.pop(get_discord_auth_service, None)


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_me_returns_profile_and_backfills_token(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    token = await create_discord_token(
        user_id, platform_user_id=None, platform_login=None
    )
    calls: list[tuple[str, str, dict]] = []

    def handler(method, url, kwargs):
        calls.append((method, url, kwargs))
        return FakeResponse(json_data=_profile())

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/discord/me")

    assert response.status_code == 200
    assert response.json() == {
        "id": "123456789",
        "username": "discord-user",
        "avatar": (
            "https://cdn.discordapp.com/avatars/123456789/"
            "avatar-hash.png?size=128"
        ),
    }
    assert len(calls) == 1
    method, url, kwargs = calls[0]
    assert method == "GET"
    assert url == "https://discord.com/api/users/@me"
    assert kwargs["headers"] == {"Authorization": "Bearer access-1"}

    async with get_db_session() as db_sess:
        stored = await db_sess.get(PlatformToken, token.id)

    assert stored.platform_user_id == "123456789"
    assert stored.platform_login == "discord-user"


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_me_returns_null_avatar_when_missing(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id)

    def handler(method, url, kwargs):
        return FakeResponse(json_data=_profile(avatar=None))

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/discord/me")

    assert response.status_code == 200
    assert response.json()["avatar"] is None


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_me_returns_404_when_not_connected(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    override_discord_dependencies(user_id, make_discord_service(lambda *a: None))

    async with _client() as client:
        response = await client.get("/api/v1/discord/me")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Discord account is not connected",
        "code": "PLATFORM_NOT_CONNECTED",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_me_requires_authentication():
    async with _client() as client:
        response = await client.get("/api/v1/discord/me")

    assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_me_returns_400_when_identify_scope_missing(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id, scopes=["guilds"])
    override_discord_dependencies(user_id, make_discord_service(lambda *a: None))

    async with _client() as client:
        response = await client.get("/api/v1/discord/me")

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Missing required Discord OAuth scopes: identify"
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_me_refreshes_expired_token(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    token = await create_discord_token(
        user_id,
        expires_at=get_datetime() - timedelta(minutes=5),
    )
    calls: list[tuple[str, str, dict]] = []

    def handler(method, url, kwargs):
        calls.append((method, url, kwargs))
        if method == "POST" and "/oauth2/token" in url:
            return FakeResponse(
                json_data={
                    "access_token": "access-2",
                    "refresh_token": "refresh-2",
                    "expires_in": 3600,
                    "scope": "identify guilds",
                    "token_type": "Bearer",
                }
            )
        if method == "GET" and url.endswith("/users/@me"):
            return FakeResponse(json_data=_profile())
        raise AssertionError(f"Unexpected request: {method} {url}")

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/discord/me")

    assert response.status_code == 200
    token_calls = [
        call for call in calls if call[0] == "POST" and "/oauth2/token" in call[1]
    ]
    assert len(token_calls) == 1
    assert token_calls[0][2]["data"]["grant_type"] == "refresh_token"
    assert token_calls[0][2]["data"]["refresh_token"] == "refresh-1"
    profile_calls = [
        call
        for call in calls
        if call[0] == "GET" and call[1].endswith("/users/@me")
    ]
    assert profile_calls[0][2]["headers"]["Authorization"] == "Bearer access-2"

    async with get_db_session() as db_sess:
        stored = await db_sess.get(PlatformToken, token.id)

    assert stored.token == "access-2"
    assert stored.refresh_token == "refresh-2"


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_me_returns_401_when_refresh_fails(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    await create_discord_token(
        user_id,
        expires_at=get_datetime() - timedelta(minutes=5),
    )

    def handler(method, url, kwargs):
        return FakeResponse(400, json_data={"error": "invalid_grant"})

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/discord/me")

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Discord connection must be re-authorized",
        "code": "PLATFORM_RECONNECT_REQUIRED",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_me_returns_400_when_profile_fetch_fails(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id)

    def handler(method, url, kwargs):
        return FakeResponse(500, json_data={"message": "boom"})

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/discord/me")

    assert response.status_code == 400
    assert response.json() == {"detail": "Discord profile fetch failed"}
