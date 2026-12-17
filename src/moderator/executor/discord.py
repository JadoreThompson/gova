from datetime import UTC, datetime
import logging

import aiohttp
import discord

from config import DISCORD_BOT_TOKEN
from moderator.action.discord import (
    DiscordAction,
    DiscordActionType,
    DiscordKickAction,
    DiscordReplyAction,
    DiscordTimeoutAction,
)
from moderator.executor.base import PlatformActionExecutor
from moderator.executor.schema import ActionResult


class DiscordActionExecutor(PlatformActionExecutor[DiscordAction]):
    def __init__(
        self, client: discord.Client, bot_token: str = DISCORD_BOT_TOKEN
    ) -> None:
        self._client = client
        self._http_client: aiohttp.ClientSession | None = None
        self._bot_token = bot_token
        self._logger = logging.getLogger(self.__class__.__name__)

    async def execute_action(
        self,
        action: DiscordAction,
        *args,
        guild_id: int,
        channel_id: int,
        message_id: int,
        **kwargs,
    ) -> ActionResult:
        if action.type == DiscordActionType.REPLY:
            reply_action: DiscordReplyAction = action
            return await self.execute_reply(
                reply_action, guild_id, channel_id, message_id
            )
        if action.type == DiscordActionType.TIMEOUT:
            timeout_action: DiscordTimeoutAction = action
            return await self.execute_timeout(timeout_action, guild_id)
        if action.type == DiscordActionType.KICK:
            kick_action: DiscordKickAction = action
            return await self.execute_kick(kick_action, guild_id)
        raise ValueError(f"Unsupported action type {action.type}")

    async def execute_reply(
        self,
        action: DiscordReplyAction,
        guild_id: int,
        channel_id: int,
        message_id: int,
    ) -> ActionResult:
        try:
            if await self._reply_exists(guild_id, channel_id, message_id):
                return ActionResult(performed=False, success=True)

            guild = await self._get_guild(guild_id)
            message = await self._get_message(guild, channel_id, message_id)
            await message.reply(action.content)
            return ActionResult(performed=True, success=True)
        except Exception as e:
            self._logger.error("Failed to perform reply", exc_info=e)
            return ActionResult(performed=True, success=False, error_msg=str(e))

    async def _reply_exists(
        self, guild_id: int, channel_id: int, message_id: int
    ) -> bool:
        http_client = self._get_http_client()
        rsp = await http_client.get(
            f"guilds/{guild_id}/messages/search",
            params={
                "channel_id": channel_id,
                "author_id": self._client.user.id,
                "replied_to_message_id": message_id,
                "limit": 1,
            },
        )
        body = await rsp.json()
        messages = body["messages"]
        return len(messages) > 0

    async def execute_kick(
        self, action: DiscordKickAction, guild_id: int
    ) -> ActionResult:
        try:
            if await self._kick_exists(guild_id, action.user_id):
                return ActionResult(performed=False, success=True)

            guild = await self._get_guild(guild_id)
            member = guild.get_member(action.user_id) or await guild.fetch_member(
                action.user_id
            )
            await member.kick()
            return ActionResult(performed=True, success=True)
        except Exception as e:
            self._logger.error("Failed to execute kick", exc_info=e)
            return ActionResult(performed=True, success=False, error_msg=str(e))

    async def _kick_exists(self, guild_id: int, member_id: int) -> bool:
        http_client = self._get_http_client()
        rsp = await http_client.get(
            f"guilds/{guild_id}/audit-logs",
            params={
                "action_type": 20,  # MEMBER_KICK = 20
                "user_id": self._client.user.id,
            },
        )
        rsp.raise_for_status()
        body = await rsp.json()

        str_member_id = str(member_id)
        for log in body["audit_log_entries"]:
            if log["target_id"] == str_member_id:
                return True

        return False

    async def execute_timeout(
        self, action: DiscordTimeoutAction, guild_id: int
    ) -> ActionResult:
        try:
            if await self._timeout_exists(action, guild_id):
                return ActionResult(performed=False, success=True)

            guild = await self._get_guild(guild_id)
            member = guild.get_member(action.user_id) or await guild.fetch_member(
                action.user_id
            )
            until = datetime.fromtimestamp(action.timestamp + action.duration, tz=UTC)
            await member.timeout(until, reason=str(action.id))
            return ActionResult(performed=True, success=True)
        except Exception as e:
            self._logger.error("Failed to execute timeout", exc_info=e)
            return ActionResult(performed=True, success=False, error_msg=str(e))

    async def _timeout_exists(
        self, action: DiscordTimeoutAction, guild_id: int
    ) -> bool:
        http_client = self._get_http_client()
        rsp = await http_client.get(
            f"guilds/{guild_id}/audit-logs",
            params={
                "action_type": 24,  # MEMBER_UPDATE = 24
                "user_id": self._client.user.id,
            },
        )
        rsp.raise_for_status()
        body = await rsp.json()

        str_member_id = str(action.user_id)
        until = datetime.fromtimestamp(action.timestamp + action.duration, tz=UTC)
        for log in body["audit_log_entries"]:
            if log["target_id"] != str_member_id:
                continue

            if log.get("reason") == str(action.id):
                return True

            for change in log.get("changes", []):
                if (
                    change["key"] == "communication_disabled_until"
                    and datetime.fromisoformat(change["new_value"]) == until
                ):
                    return True

        return False

    async def _get_guild(self, guild_id: int) -> discord.Guild:
        guild = self._client.get_guild(guild_id)
        if guild is None:
            guild = await self._client.fetch_guild(guild_id)

        return guild

    async def _get_message(
        self, guild: discord.Guild, channel_id: int, message_id: int
    ) -> discord.Message:
        channel = guild.get_channel(channel_id)
        if channel is None:
            channel = await guild.fetch_channel(channel_id)
        return await channel.fetch_message(message_id)

    def _get_http_client(self) -> aiohttp.ClientSession:
        if self._http_client is None:
            self._http_client = aiohttp.ClientSession(
                base_url="https://discord.com/api/v10/",
                headers={"Authorization": f"Bot {self._bot_token}"},
            )
        return self._http_client
