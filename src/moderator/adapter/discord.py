import discord

from moderator.adapter.base import PlatformAdapter
from moderator.enums import ModeratorPlatform
from moderator.event import ModeratorActionProposal
from moderator.service.base import BaseModeratorService
from moderator.service.discord import DiscordModeratorService
from moderator.service.schema import ChannelMessage


class DiscordAdapter(PlatformAdapter):
    def __init__(self, client: discord.Client) -> None:
        self._client = client

    @property
    def platform(self) -> ModeratorPlatform:
        return ModeratorPlatform.DISCORD

    async def process_message(
        self, message: ChannelMessage, moderator: BaseModeratorService
    ) -> ModeratorActionProposal | None:
        if not isinstance(moderator, DiscordModeratorService):
            raise TypeError(
                f"Expected DiscordModeratorService, got {type(moderator).__name__}"
            )

        discord_message = await self._resolve_message(message)
        return await moderator.process_message(discord_message)

    async def _resolve_message(self, message: ChannelMessage) -> discord.Message:
        channel_id = message.metadata.get("channel_id")
        if channel_id is None:
            raise ValueError(
                f"Discord message {message.message_id} is missing metadata.channel_id"
            )

        channel = self._client.get_channel(int(channel_id))
        if channel is None:
            channel = await self._client.fetch_channel(int(channel_id))
        return await channel.fetch_message(int(message.message_id))
