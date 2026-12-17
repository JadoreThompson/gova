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


def _guilds() -> list[dict]:
    return [
        {
            "id": "1",
            "name": "Alpha Gaming",
            "icon": "icon1",
            "owner": True,
            "permissions": "8",
        },
        {
            "id": "2",
            "name": "Beta Coding",
            "icon": None,
            "owner": False,
            "permissions": "0",
        },
        {
            "id": "3",
            "name": "Animated Guild",
            "icon": "a_animated",
            "owner": True,
            "permissions": "8",
        },
    ]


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
async def test_discord_guilds_returns_only_owned_guilds(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id)
    calls: list[tuple[str, str, dict]] = []

    def handler(method, url, kwargs):
        calls.append((method, url, kwargs))
        return FakeResponse(json_data=_guilds())

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/discord/guilds")

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": "1",
            "name": "Alpha Gaming",
            "icon": (
                "https://cdn.discordapp.com/icons/1/icon1.png?size=128"
            ),
            "owner": True,
        },
        {
            "id": "3",
            "name": "Animated Guild",
            "icon": (
                "https://cdn.discordapp.com/icons/3/"
                "a_animated.gif?size=128"
            ),
            "owner": True,
        },
    ]
    assert len(calls) == 1
    method, url, kwargs = calls[0]
    assert method == "GET"
    assert url == "https://discord.com/api/users/@me/guilds"
    assert kwargs["headers"] == {"Authorization": "Bearer access-1"}


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_guilds_searches_owned_guilds(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id)

    def handler(method, url, kwargs):
        return FakeResponse(json_data=_guilds())

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        owned_match = await client.get(
            "/api/v1/discord/guilds", params={"search": "ALPHA"}
        )
        non_owned_match = await client.get(
            "/api/v1/discord/guilds", params={"search": "BETA"}
        )
        partial_match = await client.get(
            "/api/v1/discord/guilds", params={"search": "guild"}
        )
        no_match = await client.get(
            "/api/v1/discord/guilds", params={"search": "missing"}
        )

    assert owned_match.status_code == 200
    assert [g["id"] for g in owned_match.json()] == ["1"]
    assert non_owned_match.status_code == 200
    assert non_owned_match.json() == []
    assert partial_match.status_code == 200
    assert [g["id"] for g in partial_match.json()] == ["3"]
    assert no_match.status_code == 200
    assert no_match.json() == []


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_guilds_returns_404_when_not_connected(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    override_discord_dependencies(user_id, make_discord_service(lambda *a: None))

    async with _client() as client:
        response = await client.get("/api/v1/discord/guilds")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Discord account is not connected",
        "code": "PLATFORM_NOT_CONNECTED",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_guilds_requires_authentication():
    async with _client() as client:
        response = await client.get("/api/v1/discord/guilds")

    assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_guilds_returns_400_when_guilds_scope_missing(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id, scopes=["identify"])
    override_discord_dependencies(user_id, make_discord_service(lambda *a: None))

    async with _client() as client:
        response = await client.get("/api/v1/discord/guilds")

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Missing required Discord OAuth scopes: guilds"
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_guilds_refreshes_expired_token(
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
        if method == "GET" and url.endswith("/users/@me/guilds"):
            return FakeResponse(json_data=_guilds())
        raise AssertionError(f"Unexpected request: {method} {url}")

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/discord/guilds")

    assert response.status_code == 200
    guild_calls = [
        call
        for call in calls
        if call[0] == "GET" and call[1].endswith("/users/@me/guilds")
    ]
    assert len(guild_calls) == 1
    assert guild_calls[0][2]["headers"]["Authorization"] == "Bearer access-2"

    async with get_db_session() as db_sess:
        stored = await db_sess.get(PlatformToken, token.id)

    assert stored.token == "access-2"
    assert stored.refresh_token == "refresh-2"


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_guilds_returns_400_when_fetch_fails(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    await create_discord_token(user_id)

    def handler(method, url, kwargs):
        return FakeResponse(500, json_data={"message": "boom"})

    override_discord_dependencies(user_id, make_discord_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/discord/guilds")

    assert response.status_code == 400
    assert response.json() == {"detail": "Discord guild fetch failed"}
