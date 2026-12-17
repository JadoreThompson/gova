from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace

from moderator.adapter.base import PlatformAdapter
from moderator.service.base import BaseModeratorService
from moderator.enums import ModeratorPlatform
from moderator.service.schema import ChannelMessage
from moderator.service.twitch import TwitchModeratorService


@dataclass
class ResolvedTwitchUser:
    id: str
    name: str | None = None
    display_name: str | None = None


class ResolvedTwitchMessage:
    """Read-only view of a chat message for the moderator runtime.

    It deliberately exposes no way to act on the message: actions are only
    requested by the runtime and executed by ActionEventConsumer.
    """

    def __init__(
        self,
        *,
        id: str,
        text: str,
        timestamp: datetime,
        broadcaster_id: str,
        broadcaster_name: str | None,
        broadcaster_login: str | None,
        chatter_id: str,
        chatter_name: str | None,
        chatter_login: str | None,
        reply_to_message_id: str | None,
    ) -> None:
        self.id = id
        self.text = text
        self.timestamp = timestamp
        self.broadcaster = ResolvedTwitchUser(
            id=broadcaster_id,
            name=broadcaster_login,
            display_name=broadcaster_name or broadcaster_login,
        )
        self.chatter = ResolvedTwitchUser(
            id=chatter_id,
            name=chatter_login,
            display_name=chatter_name or chatter_login,
        )
        self.reply = (
            SimpleNamespace(parent_message_id=reply_to_message_id)
            if reply_to_message_id is not None
            else None
        )


class TwitchAdapter(PlatformAdapter):
    @property
    def platform(self) -> ModeratorPlatform:
        return ModeratorPlatform.TWITCH

    async def process_message(
        self, message: ChannelMessage, moderator: BaseModeratorService
    ) -> None:
        if not isinstance(moderator, TwitchModeratorService):
            raise TypeError(
                f"Expected TwitchModeratorService, got {type(moderator).__name__}"
            )

        twitch_message = await self._resolve_message(message)
        await moderator.process_message(twitch_message)

    async def _resolve_message(self, message: ChannelMessage) -> ResolvedTwitchMessage:
        broadcaster_id = message.metadata.get("broadcaster_id")
        if broadcaster_id is None:
            raise ValueError(
                f"Twitch message {message.message_id} is missing metadata.broadcaster_id"
            )

        chatter_id = message.metadata.get("chatter_id") or message.author_id
        if chatter_id is None:
            raise ValueError(
                f"Twitch message {message.message_id} is missing metadata.chatter_id"
            )

        reply_to = message.metadata.get("reply_to_message_id")
        return ResolvedTwitchMessage(
            id=str(message.message_id),
            text=message.content,
            timestamp=message.timestamp,
            broadcaster_id=str(broadcaster_id),
            broadcaster_name=message.metadata.get("broadcaster_name"),
            broadcaster_login=message.metadata.get("broadcaster_login"),
            chatter_id=str(chatter_id),
            chatter_name=message.metadata.get("author_name"),
            chatter_login=message.metadata.get("chatter_login"),
            reply_to_message_id=str(reply_to) if reply_to is not None else None,
        )
