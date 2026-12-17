import json

import pytest
import sqlalchemy as sa

from auth.exception import (
    DiscordAuthException,
    DiscordMissingScopesException,
)
from auth.model import DiscordBotAuthorization, PlatformToken
from auth.service.discord.auth import DiscordAuthService
from core.db.session import get_db_session
from moderator.enums import ModeratorPlatform
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession
from user.model import User


def _make_service(
    *,
    scopes: str | list[str] = "identify guilds",
    profile: dict | None = None,
    guild: dict | None = None,
    token_status: int = 200,
):
    calls: list[tuple[str, str, dict]] = []
    profile = profile or {
        "id": "123456789",
        "username": "discord-user",
        "avatar": "avatar-hash",
    }

    def handler(method, url, kwargs):
        calls.append((method, url, kwargs))
        if method == "POST" and "/oauth2/token" in url:
            if token_status != 200:
                return FakeResponse(token_status, json_data={"error": "invalid_grant"})
            body = {
                "access_token": "access-1",
                "refresh_token": "refresh-1",
                "expires_in": 3600,
                "scope": scopes,
                "token_type": "Bearer",
            }
            if guild is not None:
                body["guild"] = guild
            return FakeResponse(json_data=body)
        if method == "GET" and "/users/@me" in url:
            return FakeResponse(json_data=profile)
        raise AssertionError(f"Unexpected request: {method} {url}")

    service = DiscordAuthService(
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/discord/oauth?type=user",
        bot_redirect_uri="https://example.com/auth/discord/oauth?type=bot",
        session=FakeSession(handler),
    )
    return service, calls


@pytest.mark.asyncio(loop_scope="session")
async def test_handle_callback_persists_discord_platform_token(create_user):
    user_id = create_user()
    service, _ = _make_service()

    async with get_db_session() as db_sess:
        result = await service.handle_callback("auth-code", user_id, db_sess)
        await db_sess.commit()

    assert result.user_id == user_id
    assert result.platform == ModeratorPlatform.DISCORD
    assert result.platform_user_id == "123456789"
    assert result.platform_login == "discord-user"
    assert result.scopes == ["identify", "guilds"]

    async with get_db_session() as db_sess:
        stored = await db_sess.scalar(
            sa.select(PlatformToken).where(
                PlatformToken.user_id == user_id,
                PlatformToken.platform == ModeratorPlatform.DISCORD,
            )
        )
        user = await db_sess.get(User, user_id)

    assert stored is not None
    assert stored.token == "access-1"
    assert stored.refresh_token == "refresh-1"
    assert stored.platform_user_id == "123456789"
    assert stored.platform_login == "discord-user"
    assert set(stored.scopes) == {"identify", "guilds"}
    assert stored.expires_at is not None
    assert user is not None
    payload = json.loads(user.discord_oauth_payload)
    assert payload["access_token"] == "access-1"
    assert payload["user"]["username"] == "discord-user"


@pytest.mark.asyncio(loop_scope="session")
async def test_handle_callback_updates_existing_discord_platform_token(create_user):
    user_id = create_user()
    first_service, _ = _make_service()
    second_service, _ = _make_service(
        profile={
            "id": "123456789",
            "username": "discord-user-2",
            "avatar": "avatar-2",
        }
    )

    async with get_db_session() as db_sess:
        first = await first_service.handle_callback("code-1", user_id, db_sess)
        await db_sess.commit()
    async with get_db_session() as db_sess:
        second = await second_service.handle_callback("code-2", user_id, db_sess)
        await db_sess.commit()

    assert second.id == first.id
    async with get_db_session() as db_sess:
        tokens = (
            await db_sess.scalars(
                sa.select(PlatformToken).where(
                    PlatformToken.user_id == user_id,
                    PlatformToken.platform == ModeratorPlatform.DISCORD,
                )
            )
        ).all()

    assert len(tokens) == 1
    assert tokens[0].platform_login == "discord-user-2"


@pytest.mark.asyncio(loop_scope="session")
async def test_handle_callback_rejects_missing_required_scopes(create_user):
    user_id = create_user()
    service, _ = _make_service(scopes="identify")

    with pytest.raises(DiscordMissingScopesException) as exc_info:
        async with get_db_session() as db_sess:
            await service.handle_callback("auth-code", user_id, db_sess)

    assert exc_info.value.missing_scopes == ("guilds",)
    assert "guilds" in str(exc_info.value)


@pytest.mark.asyncio(loop_scope="session")
async def test_exchange_code_rejects_error_response(create_user):
    service, _ = _make_service(token_status=400)

    with pytest.raises(DiscordAuthException):
        await service.exchange_code("bad-code")


@pytest.mark.asyncio(loop_scope="session")
async def test_handle_bot_callback_persists_authorization(create_user):
    user_id = create_user()
    service, calls = _make_service(
        scopes="bot",
        guild={"id": "987654321", "name": "Test Guild"},
    )

    async with get_db_session() as db_sess:
        result = await service.handle_bot_callback("bot-code", user_id, db_sess)
        await db_sess.commit()

    assert result.user_id == user_id
    assert result.guild_id == "987654321"
    assert result.scopes == ["bot"]
    token_call = next(call for call in calls if call[0] == "POST")
    assert token_call[2]["data"]["redirect_uri"] == (
        "https://example.com/auth/discord/oauth?type=bot"
    )

    async with get_db_session() as db_sess:
        stored = await db_sess.scalar(
            sa.select(DiscordBotAuthorization).where(
                DiscordBotAuthorization.user_id == user_id
            )
        )
    assert stored is not None
    assert stored.token == "access-1"
    assert stored.guild_id == "987654321"


@pytest.mark.asyncio(loop_scope="session")
async def test_handle_bot_callback_accepts_empty_scope_with_guild(create_user):
    user_id = create_user()
    service, _ = _make_service(
        scopes="",
        guild={"id": "987654321", "name": "Test Guild"},
    )

    async with get_db_session() as db_sess:
        result = await service.handle_bot_callback("bot-code", user_id, db_sess)
        await db_sess.commit()

    assert result.guild_id == "987654321"


@pytest.mark.asyncio(loop_scope="session")
async def test_handle_bot_callback_rejects_missing_bot_scope(create_user):
    user_id = create_user()
    service, _ = _make_service(
        scopes="identify",
        guild={"id": "987654321", "name": "Test Guild"},
    )

    with pytest.raises(DiscordMissingScopesException) as exc_info:
        async with get_db_session() as db_sess:
            await service.handle_bot_callback("bot-code", user_id, db_sess)

    assert exc_info.value.missing_scopes == ("bot",)
