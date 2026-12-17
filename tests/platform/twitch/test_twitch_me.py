from datetime import timedelta

import httpx
import pytest

from api.app import app
from api.deps import depends_jwt, get_twitch_auth_service
from auth.model import PlatformToken
from auth.service.twitch.auth import TwitchAuthService
from core.db.session import get_db_session
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform
from security.jwt.schema import JWTPayload
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession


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


def _make_service(handler) -> TwitchAuthService:
    return TwitchAuthService(
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/twitch/callback",
        session=FakeSession(handler),
    )


@pytest.fixture
def override_twitch_dependencies():
    overrides = {}

    def _apply(user_id, service):
        overrides["jwt"] = lambda: JWTPayload(
            sub=user_id, em="twitch@example.com", exp=9999999999
        )
        overrides["twitch"] = lambda: service
        app.dependency_overrides[depends_jwt] = overrides["jwt"]
        app.dependency_overrides[get_twitch_auth_service] = overrides["twitch"]

    try:
        yield _apply
    finally:
        app.dependency_overrides.pop(depends_jwt, None)
        app.dependency_overrides.pop(get_twitch_auth_service, None)


@pytest.mark.asyncio(loop_scope="session")
async def test_twitch_me_returns_profile_and_backfills_token(
    create_user, override_twitch_dependencies
):
    user_id = create_user()
    token = await _create_token(
        user_id, platform_user_id=None, platform_login=None
    )
    calls: list[tuple[str, str, dict]] = []

    def handler(method, url, kwargs):
        calls.append((method, url, kwargs))
        return FakeResponse(
            json_data={
                "data": [
                    {
                        "id": "twitch-999",
                        "login": "new-login",
                        "display_name": "New Display",
                        "profile_image_url": "https://example.com/avatar.png",
                        "created_at": "2024-01-02T03:04:05Z",
                    }
                ]
            }
        )

    override_twitch_dependencies(user_id, _make_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/twitch/me")

    assert response.status_code == 200
    assert response.json() == {
        "id": "twitch-999",
        "display_name": "New Display",
        "created_at": "2024-01-02T03:04:05Z",
    }
    assert len(calls) == 1
    method, url, kwargs = calls[0]
    assert method == "GET"
    assert url == "https://api.twitch.tv/helix/users"
    assert kwargs["headers"] == {
        "Authorization": "Bearer access-1",
        "Client-Id": "test-client-id",
    }

    async with get_db_session() as db_sess:
        stored = await db_sess.get(PlatformToken, token.id)

    assert stored.platform_user_id == "twitch-999"
    assert stored.platform_login == "new-login"


@pytest.mark.asyncio(loop_scope="session")
async def test_twitch_me_returns_404_when_not_connected(
    create_user, override_twitch_dependencies
):
    user_id = create_user()
    service = _make_service(lambda *args: None)
    override_twitch_dependencies(user_id, service)

    async with _client() as client:
        response = await client.get("/api/v1/twitch/me")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Twitch account is not connected",
        "code": "PLATFORM_NOT_CONNECTED",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_twitch_me_requires_authentication():
    async with _client() as client:
        response = await client.get("/api/v1/twitch/me")

    assert response.status_code == 401


@pytest.mark.asyncio(loop_scope="session")
async def test_twitch_me_refreshes_expired_token(
    create_user, override_twitch_dependencies
):
    user_id = create_user()
    token = await _create_token(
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
                    "scope": ["user:read:chat"],
                    "token_type": "bearer",
                }
            )
        if method == "GET" and "/helix/users" in url:
            return FakeResponse(
                json_data={
                    "data": [
                        {
                            "id": "twitch-123",
                            "login": "twitch-user",
                            "display_name": "Twitch User",
                            "created_at": "2024-01-02T03:04:05Z",
                        }
                    ]
                }
            )
        raise AssertionError(f"Unexpected request: {method} {url}")

    override_twitch_dependencies(user_id, _make_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/twitch/me")

    assert response.status_code == 200
    assert response.json()["id"] == "twitch-123"
    token_calls = [
        call for call in calls if call[0] == "POST" and "/oauth2/token" in call[1]
    ]
    assert len(token_calls) == 1
    assert token_calls[0][2]["data"]["grant_type"] == "refresh_token"
    assert token_calls[0][2]["data"]["refresh_token"] == "refresh-1"
    profile_calls = [
        call for call in calls if call[0] == "GET" and "/helix/users" in call[1]
    ]
    assert profile_calls[0][2]["headers"]["Authorization"] == "Bearer access-2"

    async with get_db_session() as db_sess:
        stored = await db_sess.get(PlatformToken, token.id)

    assert stored.token == "access-2"
    assert stored.refresh_token == "refresh-2"


@pytest.mark.asyncio(loop_scope="session")
async def test_twitch_me_returns_401_when_refresh_fails(
    create_user, override_twitch_dependencies
):
    user_id = create_user()
    await _create_token(
        user_id,
        expires_at=get_datetime() - timedelta(minutes=5),
    )

    def handler(method, url, kwargs):
        return FakeResponse(400, json_data={"message": "Invalid refresh token"})

    override_twitch_dependencies(user_id, _make_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/twitch/me")

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Twitch connection must be re-authorized",
        "code": "PLATFORM_RECONNECT_REQUIRED",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_twitch_me_returns_400_when_profile_fetch_fails(
    create_user, override_twitch_dependencies
):
    user_id = create_user()
    await _create_token(user_id)

    def handler(method, url, kwargs):
        return FakeResponse(500, json_data={"error": "boom"})

    override_twitch_dependencies(user_id, _make_service(handler))

    async with _client() as client:
        response = await client.get("/api/v1/twitch/me")

    assert response.status_code == 400
    assert response.json() == {"detail": "Twitch authentication failed"}
