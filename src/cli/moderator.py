import asyncio

import click
import discord

from config import (
    TWITCH_APP_ACCESS_TOKEN,
    TWITCH_CONDUIT_ID,
    TWITCH_CONDUIT_SHARD_COUNT,
)
from event.kafka import AIOKafkaProducerFactory
from event.publisher import AIOKafkaEventPublisher
from moderator.enums import ModeratorPlatform
from moderator.pipeline.discord import DiscordIngestionPipeline
from moderator.pipeline.twitch import TwitchIngestionPipeline
from moderator.registry import ModeratorRegistry
from moderator.service.manager import ModeratorManagerService
from moderator.service.moderator import ModeratorService
from moderator.worker.worker import ModeratorWorker
from social_media.twitch.client import TwitchClientFactory

PLATFORM_CHOICES = click.Choice(
    [platform.value for platform in ModeratorPlatform], case_sensitive=False
)


@click.group(name="moderator")
def moderator():
    pass


@moderator.command(name="worker")
@click.option("--host", type=str, required=True)
@click.option("--port", type=int, required=True)
@click.option(
    "--platform", type=PLATFORM_CHOICES, default=ModeratorPlatform.DISCORD.value
)
def worker(host, port, platform):
    selected_platform = ModeratorPlatform(platform.lower())

    async def _func():
        kafka_producer = AIOKafkaProducerFactory.create()
        await kafka_producer.start()

        try:
            event_publisher = AIOKafkaEventPublisher(kafka_producer=kafka_producer)
            moderator_service = ModeratorService(event_publisher)
            registry = ModeratorRegistry()
            moderator_manager_service = ModeratorManagerService(
                moderator_service=moderator_service,
                registry=registry,
                event_publisher=event_publisher,
            )
            if selected_platform == ModeratorPlatform.TWITCH:
                twitch_client = TwitchClientFactory.create()
                ingestion_pipeline = TwitchIngestionPipeline(
                    client=twitch_client,
                    event_publisher=event_publisher
                )
            else:
                intents = discord.Intents.default()
                intents.message_content = True
                discord_client = discord.Client(intents=intents)
                ingestion_pipeline = DiscordIngestionPipeline(
                    client=discord_client,
                    moderator_service=moderator_service,
                    moderator_manager_service=moderator_manager_service,
                    registry=registry,
                    event_publisher=event_publisher,
                )
            worker = ModeratorWorker(
                host=host,
                port=port,
                platform=selected_platform,
                moderator_manager_service=moderator_manager_service,
                pipeline=ingestion_pipeline,
            )

            async with asyncio.TaskGroup() as tg:
                tg.create_task(worker.run())

                for _ in range(5):
                    if worker.is_ready:
                        break
                    await asyncio.sleep(2)

                if not worker.is_ready:
                    raise Exception("Worker failed to ready")

                tg.create_task(ingestion_pipeline.run())
        finally:
            await kafka_producer.stop()

    asyncio.run(_func())
