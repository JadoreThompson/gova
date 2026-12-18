import asyncio
import logging

import discord

from moderator.enums import ModeratorPlatform
from config import DISCORD_BOT_TOKEN
from core.db.session import get_db_session
from event.publisher import EventPublisher
from moderator.pipeline.base import IngestionPipeline
from moderator.registry import ModeratorRegistry
from moderator.service.manager import ModeratorManagerService
from moderator.service.moderator import ModeratorService
from moderator.service.schema import ChannelMessage


class DiscordIngestionPipeline(IngestionPipeline):

    def __init__(
        self,
        client: discord.Client,
        moderator_service: ModeratorService,
        moderator_manager_service: ModeratorManagerService,
        registry: ModeratorRegistry,
        event_publisher: EventPublisher,
    ) -> None:
        self._client = client
        self._moderator_service = moderator_service
        self._moderator_manager_service = moderator_manager_service
        self._registry = registry
        self._event_publisher = event_publisher
        self._platform = ModeratorPlatform.DISCORD
        self._logger = logging.getLogger(self.__class__.__name__)

    async def run(self):
        self._assign_events()
        await self._client.start(DISCORD_BOT_TOKEN)

    @property
    def platform(self):
        return self._platform

    def _assign_events(self):

        @self._client.event
        async def on_ready() -> None:
            self._logger.info("Logged in as %s", self._client.user)

        @self._client.event
        async def on_guild_join(guild: discord.Guild) -> None:
            """Retrieve moderator from registry, if missing create it."""
            async with get_db_session() as db_sess:
                await self._moderator_manager_service.create_discord(
                    guild.id, db_sess
                )
                await db_sess.commit()

        @self._client.event
        async def on_guild_leave(guild: discord.Guild) -> None:
            """
            Remove moderator from registry
            """
            await self._moderator_manager_service.destroy(
                self._platform, str(guild.id)
            )

        @self._client.event
        async def on_message(message: discord.Message) -> None:
            """
            Transform the Discord message into the platform-agnostic model and
            publish it to Kafka for centralized moderation.
            """
            if message.guild is None:
                return
            if message.author.id == self._client.user.id:
                return

            channel_message = ChannelMessage.from_discord_message(message)
            await self._event_publisher.publish_channel_message(channel_message)
