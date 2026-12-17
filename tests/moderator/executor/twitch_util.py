from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from moderator.action.twitch import (
    TwitchBanAction,
    TwitchReplyAction,
    TwitchTimeoutAction,
)
from moderator.executor.twitch import TwitchActionExecutor

BOT_ID = "999"
BROADCASTER_ID = "111"
MESSAGE_ID = "msg-1"
USER_ID = "444"


def make_reply_action(**overrides) -> TwitchReplyAction:
    values = {
        "broadcaster_id": BROADCASTER_ID,
        "message_id": MESSAGE_ID,
        "reply_to": MESSAGE_ID,
        "content": "Please keep it civil.",
    }
    values.update(overrides)
    return TwitchReplyAction(**values)


def make_timeout_action(**overrides) -> TwitchTimeoutAction:
    values = {
        "broadcaster_id": BROADCASTER_ID,
        "message_id": MESSAGE_ID,
        "user_id": USER_ID,
        "duration": 600,
        "reason": "spam",
    }
    values.update(overrides)
    return TwitchTimeoutAction(**values)


def make_ban_action(**overrides) -> TwitchBanAction:
    values = {
        "broadcaster_id": BROADCASTER_ID,
        "message_id": MESSAGE_ID,
        "user_id": USER_ID,
        "reason": "hate speech",
    }
    values.update(overrides)
    return TwitchBanAction(**values)


def timeout_until(action: TwitchTimeoutAction) -> datetime:
    return datetime.fromtimestamp(action.timestamp + action.duration, tz=UTC)


def banned_user(expires_at: datetime | None = None) -> SimpleNamespace:
    """Stand-in for twitchio.BannedUser; expires_at=None means a permanent ban."""
    return SimpleNamespace(expires_at=expires_at)


def make_http(*banned_users) -> MagicMock:
    """Mocked twitchio HTTP client; get_banned_users yields `banned_users`."""

    async def _iter(**_kwargs):
        for user in banned_users:
            yield user

    http = MagicMock()
    http.post_chat_message = AsyncMock()
    http.post_ban_user = AsyncMock()
    http.get_banned_users = MagicMock(side_effect=_iter)
    return http


def make_executor(http: MagicMock) -> TwitchActionExecutor:
    client = MagicMock()
    client._http = http
    return TwitchActionExecutor(client, bot_id=BOT_ID)
