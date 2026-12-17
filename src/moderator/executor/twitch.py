from datetime import UTC, datetime
import logging

import twitchio

from config import TWITCH_BOT_ID
from moderator.action.twitch import (
    TwitchAction,
    TwitchActionType,
    TwitchBanAction,
    TwitchReplyAction,
    TwitchTimeoutAction,
)
from moderator.executor.base import PlatformActionExecutor
from moderator.executor.schema import ActionResult

TWITCH_TIMEOUT_MAX_SECONDS = 1209600


class TwitchActionExecutor(PlatformActionExecutor[TwitchAction]):
    def __init__(
        self, client: twitchio.Client, bot_id: str | None = TWITCH_BOT_ID
    ) -> None:
        if bot_id is None:
            raise ValueError("TwitchActionExecutor requires a bot_id (TWITCH_BOT_ID)")

        # All requests go out with the app access token (token_for=None). Twitch
        # attributes them to the bot account in bot_id, which must have granted
        # this app user:bot, user:write:chat and moderator:manage:banned_users.
        self._client = client
        self._bot_id = bot_id
        self._logger = logging.getLogger(self.__class__.__name__)

    async def execute_action(
        self,
        action: TwitchAction,
        *args,
        broadcaster_id: str,
        message_id: str,
        **kwargs,
    ) -> ActionResult:
        if action.type == TwitchActionType.REPLY:
            reply_action: TwitchReplyAction = action
            return await self.execute_reply(reply_action, broadcaster_id, message_id)
        if action.type == TwitchActionType.TIMEOUT:
            timeout_action: TwitchTimeoutAction = action
            return await self.execute_timeout(timeout_action, broadcaster_id)
        if action.type == TwitchActionType.BAN:
            ban_action: TwitchBanAction = action
            return await self.execute_ban(ban_action, broadcaster_id)
        raise ValueError(f"Unsupported action type {action.type}")

    async def execute_reply(
        self, action: TwitchReplyAction, broadcaster_id: str, message_id: str
    ) -> ActionResult:
        # Twitch has no way to look up whether we've already replied to a
        # message, so replies are sent unconditionally.
        try:
            await self._client._http.post_chat_message(
                broadcaster_id=broadcaster_id,
                sender_id=self._bot_id,
                message=action.content,
                token_for=None,
                reply_to_message_id=message_id,
            )
            return ActionResult(performed=True, success=True)
        except Exception as e:
            self._logger.error("Failed to perform reply", exc_info=e)
            return ActionResult(performed=True, success=False, error_msg=str(e))

    async def execute_timeout(
        self, action: TwitchTimeoutAction, broadcaster_id: str
    ) -> ActionResult:
        try:
            until = datetime.fromtimestamp(action.timestamp + action.duration, tz=UTC)
            banned = await self._get_banned_user(broadcaster_id, action.user_id)
            # Permanently banned (no expiry) or already timed out until at least
            # the intended end: the timeout is already in effect.
            if banned is not None and (
                banned.expires_at is None or banned.expires_at >= until
            ):
                return ActionResult(performed=False, success=True)

            # Twitch durations are relative to now; derive the remaining time
            # from the action's own timestamp so retries don't extend the timeout.
            remaining = int((until - datetime.now(UTC)).total_seconds())
            if remaining <= 0:
                return ActionResult(performed=False, success=True)

            await self._client._http.post_ban_user(
                broadcaster_id=broadcaster_id,
                moderator_id=self._bot_id,
                token_for=None,
                user_id=action.user_id,
                duration=min(remaining, TWITCH_TIMEOUT_MAX_SECONDS),
                reason=action.reason,
            )
            return ActionResult(performed=True, success=True)
        except Exception as e:
            self._logger.error("Failed to execute timeout", exc_info=e)
            return ActionResult(performed=True, success=False, error_msg=str(e))

    async def execute_ban(
        self, action: TwitchBanAction, broadcaster_id: str
    ) -> ActionResult:
        try:
            banned = await self._get_banned_user(broadcaster_id, action.user_id)
            # A timed-out user has an expiry; only a permanent ban counts as done.
            if banned is not None and banned.expires_at is None:
                return ActionResult(performed=False, success=True)

            await self._client._http.post_ban_user(
                broadcaster_id=broadcaster_id,
                moderator_id=self._bot_id,
                token_for=None,
                user_id=action.user_id,
                reason=action.reason,
            )
            return ActionResult(performed=True, success=True)
        except Exception as e:
            self._logger.error("Failed to execute ban", exc_info=e)
            return ActionResult(performed=True, success=False, error_msg=str(e))

    async def _get_banned_user(
        self, broadcaster_id: str, user_id: str
    ) -> twitchio.BannedUser | None:
        # Twitch accepts the app access token here only for broadcasters that
        # granted this app moderator:manage:banned_users.
        async for banned in self._client._http.get_banned_users(
            broadcaster_id=broadcaster_id,
            token_for=None,
            user_ids=[user_id],
            max_results=1,
        ):
            return banned
        return None
