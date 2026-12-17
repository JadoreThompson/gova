import aiohttp
import pytest

from auth.exception import TwitchAuthException
from auth.service.twitch.auth import TwitchAuthService
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession


def _make_service(handler) -> TwitchAuthService:
    return TwitchAuthService(
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/twitch/callback",
        session=FakeSession(handler),
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_refresh_token_posts_refresh_grant_and_returns_tokens():
    calls: list[tuple[str, str, dict]] = []

    def handler(method, url, kwargs):
        calls.append((method, url, kwargs))
        return FakeResponse(
            json_data={
                "access_token": "access-2",
                "refresh_token": "refresh-2",
                "expires_in": 3600,
                "scope": ["user:read:chat"],
                "token_type": "bearer",
            }
        )

    service = _make_service(handler)
    result = await service.refresh_token("refresh-1")

    assert result.access_token == "access-2"
    assert result.refresh_token == "refresh-2"
    assert result.expires_in == 3600
    assert len(calls) == 1
    method, url, kwargs = calls[0]
    assert method == "POST"
    assert url.endswith("/oauth2/token")
    assert kwargs["data"] == {
        "client_id": "test-client-id",
        "client_secret": "test-client-secret",
        "grant_type": "refresh_token",
        "refresh_token": "refresh-1",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_refresh_token_raises_on_error_response():
    def handler(method, url, kwargs):
        return FakeResponse(400, json_data={"message": "Invalid refresh token"})

    service = _make_service(handler)
    with pytest.raises(TwitchAuthException):
        await service.refresh_token("refresh-1")


@pytest.mark.asyncio(loop_scope="session")
async def test_refresh_token_raises_on_network_error():
    def handler(method, url, kwargs):
        raise aiohttp.ClientError("boom")

    service = _make_service(handler)
    with pytest.raises(TwitchAuthException):
        await service.refresh_token("refresh-1")
