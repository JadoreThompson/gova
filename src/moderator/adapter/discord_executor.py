import asyncio
import logging
from datetime import timedelta
from typing import Any

import aiohttp
import discord
from discord.http import Route

from lib.util import get_datetime
from moderator.action.discord import (
    DiscordKickAction,
    DiscordReplyAction,
    DiscordTimeoutAction,
)
from moderator.action.execution import (
    ActionExecutionError,
    ActionExecutionResult,
)
from moderator.adapter.executor import PlatformActionExecutor
from moderator.enums import ModeratorPlatform


class DiscordActionExecutor(PlatformActionExecutor):
    def __init__(self, client: discord.Client) -> None:
        self._client = client
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def platform(self) -> ModeratorPlatform:
        return ModeratorPlatform.DISCORD

    async def execute_action(
        self,
        action: Any,
        context: dict[str, Any],
        platform_user_id: str | None,
    ) -> ActionExecutionResult:
        try:
            if isinstance(action, DiscordReplyAction):
                return await self._execute_reply(action, context)
            if isinstance(action, DiscordTimeoutAction):
                return await self._execute_timeout(
                    action, context, platform_user_id
                )
            if isinstance(action, DiscordKickAction):
                return await self._execute_kick(action, context, platform_user_id)
            raise ActionExecutionError(
                f"Unsupported Discord action: {action!r}", retryable=False
            )
        except ActionExecutionError:
            raise
        except discord.Forbidden as exc:
            raise ActionExecutionError(
                "Discord bot lacks permission or was removed from the guild",
                retryable=False,
            ) from exc
        except discord.NotFound as exc:
            raise ActionExecutionError(
                "Discord target was not found", retryable=False
            ) from exc
        except discord.RateLimited as exc:
            raise ActionExecutionError(
                f"Discord rate limit: {exc}", retryable=True
            ) from exc
        except discord.DiscordServerError as exc:
            raise ActionExecutionError(
                f"Discord server error: {exc}", retryable=True
            ) from exc
        except discord.HTTPException as exc:
            raise ActionExecutionError(
                f"Discord HTTP error: {exc}",
                retryable=exc.status == 429 or exc.status >= 500,
            ) from exc
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
            raise ActionExecutionError(
                f"Discord network error: {exc}", retryable=True
            ) from exc

    async def _get_guild(self, guild_id: int) -> discord.Guild:
        guild = self._client.get_guild(guild_id)
        if guild is not None:
            return guild
        try:
            return await self._client.fetch_guild(guild_id)
        except (discord.NotFound, discord.Forbidden) as exc:
            raise ActionExecutionError(
                f"Bot is not in Discord guild {guild_id}", retryable=False
            ) from exc

    @staticmethod
    def _require_int(context: dict[str, Any], key: str) -> int:
        value = context.get(key)
        if value is None:
            raise ActionExecutionError(
                f"Discord action context is missing '{key}'", retryable=False
            )
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise ActionExecutionError(
                f"Discord action context has invalid '{key}'", retryable=False
            ) from exc

    async def _get_channel(self, channel_id: int):
        channel = self._client.get_channel(channel_id)
        if channel is None:
            channel = await self._client.fetch_channel(channel_id)
        return channel

    def _get_bot_user_id(self) -> int:
        user = self._client.user
        if user is None:
            raise ActionExecutionError(
                "Discord client is not logged in", retryable=False
            )
        return int(user.id)

    async def _find_bot_reply(
        self,
        guild_id: int,
        target_message_id: int,
        bot_user_id: int,
    ) -> str | None:
        route = Route(
            "GET",
            "/guilds/{guild_id}/messages/search",
            guild_id=guild_id,
        )
        try:
            data = await self._client.http.request(
                route,
                params={
                    "author_id": str(bot_user_id),
                    "replied_to_message_id": str(target_message_id),
                    "limit": 5,
                },
            )
        except discord.NotFound:
            return None
        except discord.Forbidden as exc:
            raise ActionExecutionError(
                "Discord bot lacks permission to search guild messages",
                retryable=False,
            ) from exc
        except discord.HTTPException as exc:
            if exc.status == 429 or exc.status >= 500:
                raise ActionExecutionError(
                    f"Discord search failed: {exc}", retryable=True
                ) from exc
            raise ActionExecutionError(
                f"Discord search failed: {exc}", retryable=False
            ) from exc

        raw_messages = data.get("messages", []) if isinstance(data, dict) else []
        flattened: list[dict[str, Any]] = []
        for item in raw_messages:
            if isinstance(item, list):
                flattened.extend(
                    entry for entry in item if isinstance(entry, dict)
                )
            elif isinstance(item, dict):
                flattened.append(item)

        for message in flattened:
            author = message.get("author") or {}
            reference = message.get("message_reference") or {}
            if str(author.get("id")) != str(bot_user_id):
                continue
            if str(reference.get("message_id")) != str(target_message_id):
                continue
            return str(message.get("id"))
        return None

    async def _execute_reply(
        self,
        action: DiscordReplyAction,
        context: dict[str, Any],
    ) -> ActionExecutionResult:
        guild_id = self._require_int(context, "guild_id")
        channel_id = self._require_int(context, "channel_id")
        target_message_id = int(action.reply_to)
        guild = await self._get_guild(guild_id)
        bot_user_id = self._get_bot_user_id()

        existing_reply_id = await self._find_bot_reply(
            guild.id, target_message_id, bot_user_id
        )
        if existing_reply_id is not None:
            return ActionExecutionResult(
                performed=False,
                already_performed=True,
                details={"reply_message_id": existing_reply_id},
            )

        try:
            channel = await self._get_channel(channel_id)
            message = await channel.fetch_message(target_message_id)
            reply = await message.reply(action.content)
        except discord.NotFound as exc:
            raise ActionExecutionError(
                f"Discord target message {target_message_id} was not found",
                retryable=False,
            ) from exc
        return ActionExecutionResult(
            performed=True,
            details={"reply_message_id": getattr(reply, "id", None)},
        )

    async def _get_member(self, guild: discord.Guild, user_id: int):
        member = guild.get_member(user_id)
        if member is not None:
            return member
        try:
            return await guild.fetch_member(user_id)
        except discord.NotFound as exc:
            raise ActionExecutionError(
                f"Discord member {user_id} is not in guild {guild.id}",
                retryable=False,
            ) from exc

    async def _execute_timeout(
        self,
        action: DiscordTimeoutAction,
        context: dict[str, Any],
        platform_user_id: str | None,
    ) -> ActionExecutionResult:
        guild_id = self._require_int(context, "guild_id")
        user_id = int(action.user_id)
        guild = await self._get_guild(guild_id)
        member = await self._get_member(guild, user_id)
        now = get_datetime()
        timed_out_until = getattr(member, "timed_out_until", None)
        if timed_out_until is not None:
            if timed_out_until.tzinfo is None:
                timed_out_until = timed_out_until.replace(tzinfo=now.tzinfo)
            if timed_out_until > now:
                return ActionExecutionResult(
                    performed=False,
                    already_performed=True,
                    details={"timed_out_until": timed_out_until.isoformat()},
                )
        await member.timeout(now + timedelta(seconds=int(action.duration)))
        return ActionExecutionResult(performed=True)

    async def _execute_kick(
        self,
        action: DiscordKickAction,
        context: dict[str, Any],
        platform_user_id: str | None,
    ) -> ActionExecutionResult:
        guild_id = self._require_int(context, "guild_id")
        user_id = int(action.user_id)
        guild = await self._get_guild(guild_id)

        try:
            await guild.fetch_ban(discord.Object(id=user_id))
        except discord.NotFound:
            pass
        except discord.HTTPException:
            pass
        else:
            return ActionExecutionResult(
                performed=False,
                already_performed=True,
                details={"banned": True},
            )

        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except discord.NotFound:
                return ActionExecutionResult(
                    performed=False,
                    already_performed=True,
                    details={"absent": True},
                )
        await guild.kick(member)
        return ActionExecutionResult(performed=True)
