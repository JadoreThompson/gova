from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace

import twitchio

from config import TWITCH_APP_ACCESS_TOKEN, TWITCH_BOT_ID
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


class ResolvedTwitchChatter(ResolvedTwitchUser):
    def __init__(
        self,
        adapter: "TwitchAdapter",
        broadcaster_id: str,
        id: str,
        name: str | None = None,
        display_name: str | None = None,
    ) -> None:
        super().__init__(id=id, name=name, display_name=display_name)
        self._adapter = adapter
        self._broadcaster_id = broadcaster_id

    async def timeout(
        self,
        moderator: str | None = None,
        duration: int = 600,
        reason: str | None = None,
    ) -> None:
        await self._adapter.timeout_user(
            broadcaster_id=self._broadcaster_id,
            user_id=self.id,
            moderator_id=moderator,
            duration=duration,
            reason=reason,
        )

    async def ban(
        self,
        moderator: str | None = None,
        reason: str | None = None,
    ) -> None:
        await self._adapter.ban_user(
            broadcaster_id=self._broadcaster_id,
            user_id=self.id,
            moderator_id=moderator,
            reason=reason,
        )


class ResolvedTwitchMessage:
    def __init__(
        self,
        *,
        adapter: "TwitchAdapter",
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
        self._adapter = adapter
        self.id = id
        self.text = text
        self.timestamp = timestamp
        self.broadcaster = ResolvedTwitchUser(
            id=broadcaster_id,
            name=broadcaster_login,
            display_name=broadcaster_name or broadcaster_login,
        )
        self.chatter = ResolvedTwitchChatter(
            adapter=adapter,
            broadcaster_id=broadcaster_id,
            id=chatter_id,
            name=chatter_login,
            display_name=chatter_name or chatter_login,
        )
        self.reply = (
            SimpleNamespace(parent_message_id=reply_to_message_id)
            if reply_to_message_id is not None
            else None
        )

    async def respond(
        self,
        content: str,
        *,
        me: bool = False,
        token_for: str | None = None,
    ) -> None:
        message = f"/me {content}" if me else content
        await self._adapter.send_message(
            broadcaster_id=self.broadcaster.id,
            content=message,
            token_for=token_for,
        )


class TwitchAdapter(PlatformAdapter):
    def __init__(self, client: twitchio.AutoClient) -> None:
        self._client = client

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
            adapter=self,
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

    def _get_http(self):
        return self._client._http

    async def send_message(
        self,
        *,
        broadcaster_id: str,
        content: str,
        token_for: str | None = None,
    ) -> None:
        sender_id = TWITCH_BOT_ID or token_for
        await self._get_http().post_chat_message(
            broadcaster_id=broadcaster_id,
            sender_id=sender_id,
            message=content,
            token_for=token_for,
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
