from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from lib.util import get_datetime
from moderator.action.discord import DiscordKickAction, DiscordTimeoutAction
from moderator.action.execution import ActionExecutionError
from moderator.action.twitch import TwitchTimeoutAction
from moderator.adapter.discord_executor import DiscordActionExecutor
from moderator.adapter.twitch_executor import TwitchActionExecutor


class FakeMember:
    def __init__(self, user_id: int, timed_out_until=None) -> None:
        self.id = user_id
        self.timed_out_until = timed_out_until
        self.timeout = AsyncMock()

    def __str__(self) -> str:
        return str(self.id)


class FakeGuild:
    def __init__(self, member=None) -> None:
        self.id = 10
        self._member = member
        self.kick = AsyncMock()
        self.fetch_member = AsyncMock(return_value=member)
        self.fetch_ban = AsyncMock()

    def get_member(self, user_id: int):
        if self._member is not None and self._member.id == user_id:
            return self._member
        return None


class FakeDiscordClient:
    def __init__(self, guild=None, user_id: int = 99) -> None:
        self._guild = guild
        self.user = SimpleNamespace(id=user_id)
        self.http = SimpleNamespace(request=AsyncMock())

    def get_guild(self, guild_id: int):
        return self._guild

    async def fetch_guild(self, guild_id: int):
        if self._guild is None:
            import discord

            raise discord.NotFound(
                SimpleNamespace(status=404, reason="Not Found"), "not found"
            )
        return self._guild

    def get_channel(self, channel_id: int):
        return None

    async def fetch_channel(self, channel_id: int):
        raise AssertionError("not used")


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_timeout_skips_member_already_timed_out():
    member = FakeMember(7, timed_out_until=get_datetime() + timedelta(hours=1))
    guild = FakeGuild(member)
    adapter = DiscordActionExecutor(FakeDiscordClient(guild))

    result = await adapter.execute_action(
        DiscordTimeoutAction(user_id=7, duration=600),
        {"guild_id": "10"},
        "7",
    )

    assert result.already_performed is True
    assert result.performed is False
    member.timeout.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_kick_skips_member_already_absent():
    guild = FakeGuild(member=None)
    adapter = DiscordActionExecutor(FakeDiscordClient(guild))
    import discord

    not_found = discord.NotFound(
        SimpleNamespace(status=404, reason="Not Found"), "not found"
    )
    guild.fetch_ban = AsyncMock(side_effect=not_found)
    guild.fetch_member = AsyncMock(side_effect=not_found)

    result = await adapter.execute_action(
        DiscordKickAction(user_id=7),
        {"guild_id": "10"},
        "7",
    )

    assert result.already_performed is True
    guild.kick.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_discord_execution_fails_fast_when_bot_removed_from_guild():
    adapter = DiscordActionExecutor(FakeDiscordClient(guild=None))

    with pytest.raises(ActionExecutionError) as exc_info:
        await adapter.execute_action(
            DiscordKickAction(user_id=7),
            {"guild_id": "10"},
            "7",
        )

    assert exc_info.value.retryable is False


class FakeBannedUser:
    def __init__(self, expires_at) -> None:
        self.user = SimpleNamespace(id="42")
        self.expires_at = expires_at


class FakeTwitchHTTP:
    def __init__(self, banned=None) -> None:
        self._banned = banned
        self.post_ban_user = AsyncMock()

    def get_banned_users(self, **kwargs):
        async def _iterator():
            if self._banned is not None:
                yield self._banned

        return _iterator()


@pytest.mark.asyncio(loop_scope="session")
async def test_twitch_timeout_skips_user_already_timed_out(monkeypatch):
    monkeypatch.setattr("moderator.adapter.twitch_executor.TWITCH_BOT_ID", "bot-1")
    banned = FakeBannedUser(get_datetime() + timedelta(hours=1))
    http = FakeTwitchHTTP(banned=banned)
    client = SimpleNamespace(_http=http)
    adapter = TwitchActionExecutor(client)

    result = await adapter.execute_action(
        TwitchTimeoutAction(user_id="42", duration=600),
        {"broadcaster_id": "1"},
        "42",
    )

    assert result.already_performed is True
    http.post_ban_user.assert_not_awaited()
