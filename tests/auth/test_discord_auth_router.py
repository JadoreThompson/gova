import httpx
import pytest

from api.app import app
from api.deps import depends_jwt, get_discord_auth_service
from auth.service.discord.auth import DiscordAuthService
from security.jwt.schema import JWTPayload
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


def _make_service(scope: str) -> DiscordAuthService:
    def handler(method, url, kwargs):
        if method == "POST" and "/oauth2/token" in url:
            return FakeResponse(
                json_data={
                    "access_token": "access-1",
                    "refresh_token": "refresh-1",
                    "expires_in": 3600,
                    "scope": scope,
                    "token_type": "Bearer",
                }
            )
        if method == "GET" and "/users/@me" in url:
            return FakeResponse(
                json_data={
                    "id": "123456789",
                    "username": "discord-user",
                    "avatar": "avatar-hash",
                }
            )
        raise AssertionError(f"Unexpected request: {method} {url}")

    return DiscordAuthService(
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/discord/oauth?type=user",
        bot_redirect_uri="https://example.com/auth/discord/oauth?type=bot",
        session=FakeSession(handler),
    )


@pytest.fixture
def override_discord_dependencies():
    overrides = {}

    def _apply(user_id, service):
        overrides["jwt"] = lambda: JWTPayload(
            sub=user_id, em="discord@example.com", exp=9999999999
        )
        overrides["discord"] = lambda: service
        app.dependency_overrides[depends_jwt] = overrides["jwt"]
        app.dependency_overrides[get_discord_auth_service] = overrides["discord"]

    try:
        yield _apply
    finally:
        app.dependency_overrides.pop(depends_jwt, None)
        app.dependency_overrides.pop(get_discord_auth_service, None)


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_oauth_callback_returns_204(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    override_discord_dependencies(user_id, _make_service("identify guilds"))

    async with _client() as client:
        response = await client.post(
            "/api/v1/auth/discord/oauth",
            json={"code": "auth-code"},
        )

    assert response.status_code == 204


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_oauth_callback_missing_scope_returns_error(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    override_discord_dependencies(user_id, _make_service("identify"))

    async with _client() as client:
        response = await client.post(
            "/api/v1/auth/discord/oauth",
            json={"code": "auth-code"},
        )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Missing required Discord OAuth scopes: guilds"
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_bot_oauth_callback_returns_204(
    create_user, override_discord_dependencies
):
    user_id = create_user()
    override_discord_dependencies(user_id, _make_service("bot"))

    async with _client() as client:
        response = await client.post(
            "/api/v1/auth/discord/oauth/bot",
            json={"code": "bot-code", "guild_id": "987654321"},
        )

    assert response.status_code == 204
