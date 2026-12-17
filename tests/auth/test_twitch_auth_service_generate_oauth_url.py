from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

from auth.service.twitch.auth import TWITCH_OAUTH_SCOPES, TwitchAuthService


def test_generate_oauth_url_requests_chat_and_moderation_scopes():
    service = TwitchAuthService(
        event_publisher=MagicMock(),
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/twitch/callback",
    )

    url = service.generate_oauth_url(state="user-state")

    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "id.twitch.tv"
    assert parsed.path == "/oauth2/authorize"
    assert query["client_id"] == ["test-client-id"]
    assert query["redirect_uri"] == ["https://example.com/auth/twitch/callback"]
    assert query["response_type"] == ["code"]
    assert query["scope"] == [" ".join(TWITCH_OAUTH_SCOPES)]
    assert query["state"] == ["user-state"]
    assert {"user:read:chat", "user:write:chat", "moderator:manage:banned_users"} <= set(
        TWITCH_OAUTH_SCOPES
    )
