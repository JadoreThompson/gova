import asyncio
import logging
from typing import Any

import aiohttp
import twitchio

from config import TWITCH_APP_ACCESS_TOKEN, TWITCH_BOT_ID
from lib.util import get_datetime
from moderator.action.execution import (
    ActionExecutionError,
    ActionExecutionResult,
)
from moderator.action.twitch import (
    TwitchBanAction,
    TwitchReplyAction,
    TwitchTimeoutAction,
)
from moderator.adapter.executor import PlatformActionExecutor
from moderator.enums import ModeratorPlatform

TWITCH_TIMEOUT_MAX_SECONDS = 1209600


class TwitchActionExecutor(PlatformActionExecutor):
    def __init__(self, client: twitchio.AutoClient) -> None:
        self._client = client
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def platform(self) -> ModeratorPlatform:
        return ModeratorPlatform.TWITCH

    def _get_http(self):
        return self._client._http

    async def execute_action(
        self,
        action: Any,
        context: dict[str, Any],
        platform_user_id: str | None,
    ) -> ActionExecutionResult:
        try:
            if isinstance(action, TwitchReplyAction):
                return await self._execute_reply(action, context)
            if isinstance(action, TwitchTimeoutAction):
                return await self._execute_timeout(action, context, platform_user_id)
            if isinstance(action, TwitchBanAction):
                return await self._execute_ban(action, context, platform_user_id)
            raise ActionExecutionError(
                f"Unsupported Twitch action: {action!r}", retryable=False
            )
        except ActionExecutionError:
            raise
        except twitchio.HTTPException as exc:
            raise ActionExecutionError(
                f"Twitch HTTP error {exc.status}: {exc}",
                retryable=exc.status == 429 or exc.status >= 500,
            ) from exc
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
            raise ActionExecutionError(
                f"Twitch network error: {exc}", retryable=True
            ) from exc

    @staticmethod
    def _require_context(context: dict[str, Any], key: str) -> str:
        value = context.get(key)
        if value is None:
            raise ActionExecutionError(
                f"Twitch action context is missing '{key}'", retryable=False
            )
        return str(value)

    def _require_bot_id(self) -> str:
        if not TWITCH_BOT_ID:
            raise ActionExecutionError(
                "TWITCH_BOT_ID is not configured", retryable=False
            )
        return TWITCH_BOT_ID

    async def send_message(
        self,
        *,
        broadcaster_id: str,
        content: str,
        token_for: str | None = None,
        reply_to_message_id: str | None = None,
    ):
        token = token_for or TWITCH_BOT_ID
        sender_id = TWITCH_BOT_ID or token
        return await self._get_http().post_chat_message(
            broadcaster_id=broadcaster_id,
            sender_id=sender_id,
            message=content,
            token_for=token,
            reply_to_message_id=reply_to_message_id,
        )

    async def timeout_user(
        self,
        *,
        broadcaster_id: str,
        user_id: str,
        moderator_id: str | None = None,
        duration: int = 600,
        reason: str | None = None,
    ) -> None:
        moderator = moderator_id or TWITCH_BOT_ID
        await self._get_http().post_ban_user(
            broadcaster_id=broadcaster_id,
            moderator_id=moderator,
            token_for=moderator,
            user_id=user_id,
            duration=duration,
            reason=reason,
        )

    async def ban_user(
        self,
        *,
        broadcaster_id: str,
        user_id: str,
        moderator_id: str | None = None,
        reason: str | None = None,
    ) -> None:
        moderator = moderator_id or TWITCH_BOT_ID
        self._client._http._app_token = TWITCH_APP_ACCESS_TOKEN
        await self._get_http().post_ban_user(
            broadcaster_id=broadcaster_id,
            moderator_id=moderator,
            token_for=moderator,
            user_id=user_id,
            reason=reason,
        )

    async def _get_existing_ban(
        self,
        broadcaster_id: str,
        user_id: str,
    ):
        bot_id = self._require_bot_id()
        iterator = self._get_http().get_banned_users(
            broadcaster_id=broadcaster_id,
            token_for=bot_id,
            user_ids=[user_id],
            max_results=1,
        )
        async for banned in iterator:
            if str(getattr(banned.user, "id", "")) == str(user_id):
                return banned
            return banned
        return None

    async def _execute_reply(
        self,
        action: TwitchReplyAction,
        context: dict[str, Any],
    ) -> ActionExecutionResult:
        broadcaster_id = self._require_context(context, "broadcaster_id")
        reply_to = str(action.reply_to or context.get("message_id") or "")
        response = await self.send_message(
            broadcaster_id=broadcaster_id,
            content=action.content,
            reply_to_message_id=reply_to or None,
        )
        details: dict[str, Any] = {}
        if isinstance(response, dict):
            data = response.get("data") or []
            if data and isinstance(data[0], dict):
                message_id = data[0].get("message_id")
                if message_id is not None:
                    details["message_id"] = message_id
        return ActionExecutionResult(performed=True, details=details)

    async def _execute_timeout(
        self,
        action: TwitchTimeoutAction,
        context: dict[str, Any],
        platform_user_id: str | None,
    ) -> ActionExecutionResult:
        broadcaster_id = self._require_context(context, "broadcaster_id")
        user_id = str(action.user_id)
        existing = await self._get_existing_ban(broadcaster_id, user_id)
        if existing is not None:
            expires_at = getattr(existing, "expires_at", None)
            if expires_at is None:
                return ActionExecutionResult(
                    performed=False,
                    already_performed=True,
                    details={"banned": True},
                )
            if expires_at > get_datetime():
                return ActionExecutionResult(
                    performed=False,
                    already_performed=True,
                    details={"expires_at": expires_at.isoformat()},
                )

        duration = max(1, min(action.duration, TWITCH_TIMEOUT_MAX_SECONDS))
        await self.timeout_user(
            broadcaster_id=broadcaster_id,
            user_id=user_id,
            duration=duration,
            reason=action.reason,
        )
        return ActionExecutionResult(performed=True)

    async def _execute_ban(
        self,
        action: TwitchBanAction,
        context: dict[str, Any],
        platform_user_id: str | None,
    ) -> ActionExecutionResult:
        broadcaster_id = self._require_context(context, "broadcaster_id")
        user_id = str(action.user_id)
        existing = await self._get_existing_ban(broadcaster_id, user_id)
        if existing is not None and getattr(existing, "expires_at", None) is None:
            return ActionExecutionResult(
                performed=False,
                already_performed=True,
                details={"banned": True},
            )

        await self.ban_user(
            broadcaster_id=broadcaster_id,
            user_id=user_id,
            reason=action.reason,
        )
        return ActionExecutionResult(performed=True)
