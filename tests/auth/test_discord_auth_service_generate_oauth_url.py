from urllib.parse import parse_qs, urlparse

from auth.service.discord.auth import (
    DISCORD_BOT_OAUTH_SCOPES,
    DISCORD_OAUTH_SCOPES,
    DiscordAuthService,
)


def _service() -> DiscordAuthService:
    return DiscordAuthService(
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/discord/oauth?type=user",
        bot_redirect_uri="https://example.com/auth/discord/oauth?type=bot",
    )


def test_generate_oauth_url_requests_identify_and_guilds_scopes():
    url = _service().generate_oauth_url(state="user-state")

    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "discord.com"
    assert parsed.path == "/oauth2/authorize"
    assert query["client_id"] == ["test-client-id"]
    assert query["redirect_uri"] == [
        "https://example.com/auth/discord/oauth?type=user"
    ]
    assert query["response_type"] == ["code"]
    assert query["scope"] == [" ".join(DISCORD_OAUTH_SCOPES)]
    assert query["state"] == ["user-state"]
    assert {"identify", "guilds"} == set(DISCORD_OAUTH_SCOPES)


def test_generate_bot_oauth_url_requests_bot_scope():
    url = _service().generate_bot_oauth_url(permissions=8)

    query = parse_qs(urlparse(url).query)
    assert query["redirect_uri"] == [
        "https://example.com/auth/discord/oauth?type=bot"
    ]
    assert query["scope"] == [" ".join(DISCORD_BOT_OAUTH_SCOPES)]
    assert query["permissions"] == ["8"]
    assert set(DISCORD_BOT_OAUTH_SCOPES) == {"bot"}
