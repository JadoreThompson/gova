from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from moderator.action.discord import (
    DiscordKickAction,
    DiscordReplyAction,
    DiscordTimeoutAction,
)
from moderator.executor.discord import DiscordActionExecutor

BOT_ID = 999
GUILD_ID = 111
CHANNEL_ID = 222
MESSAGE_ID = 333
USER_ID = 444


def make_reply_action(**overrides) -> DiscordReplyAction:
    values = {
        "guild_id": GUILD_ID,
        "channel_id": CHANNEL_ID,
        "message_id": MESSAGE_ID,
        "reply_to": MESSAGE_ID,
        "content": "Please keep it civil.",
    }
    values.update(overrides)
    return DiscordReplyAction(**values)


def make_kick_action(**overrides) -> DiscordKickAction:
    values = {
        "guild_id": GUILD_ID,
        "channel_id": CHANNEL_ID,
        "message_id": MESSAGE_ID,
        "user_id": USER_ID,
    }
    values.update(overrides)
    return DiscordKickAction(**values)


def make_timeout_action(**overrides) -> DiscordTimeoutAction:
    values = {
        "guild_id": GUILD_ID,
        "channel_id": CHANNEL_ID,
        "message_id": MESSAGE_ID,
        "user_id": USER_ID,
        "duration": 600,
        "timestamp": 1_800_000_000,
    }
    values.update(overrides)
    return DiscordTimeoutAction(**values)


def timeout_until(action: DiscordTimeoutAction) -> datetime:
    return datetime.fromtimestamp(action.timestamp + action.duration, tz=UTC)


def make_response(body: Any) -> MagicMock:
    rsp = MagicMock()
    rsp.json = AsyncMock(return_value=body)
    rsp.raise_for_status = MagicMock()
    return rsp


def make_http_client(body: Any) -> MagicMock:
    """Stand-in for the aiohttp session; `get` resolves to a response with `body`."""
    http = MagicMock()
    http.get = AsyncMock(return_value=make_response(body))
    return http


class FakeDiscord:
    """Mocked discord.Client graph: client -> guild -> channel/member -> message."""

    def __init__(self, *, cached: bool = True) -> None:
        self.message = MagicMock()
        self.message.reply = AsyncMock()

        self.channel = MagicMock()
        self.channel.fetch_message = AsyncMock(return_value=self.message)

        self.member = MagicMock()
        self.member.kick = AsyncMock()
        self.member.timeout = AsyncMock()

        self.guild = MagicMock()
        self.guild.get_channel = MagicMock(
            return_value=self.channel if cached else None
        )
        self.guild.fetch_channel = AsyncMock(return_value=self.channel)
        self.guild.get_member = MagicMock(return_value=self.member if cached else None)
        self.guild.fetch_member = AsyncMock(return_value=self.member)

        self.client = MagicMock()
        self.client.user.id = BOT_ID
        self.client.get_guild = MagicMock(return_value=self.guild if cached else None)
        self.client.fetch_guild = AsyncMock(return_value=self.guild)


def make_executor(
    discord_fake: FakeDiscord, http_client: MagicMock
) -> DiscordActionExecutor:
    executor = DiscordActionExecutor(discord_fake.client, bot_token="test-token")
    executor._http_client = http_client
    return executor
