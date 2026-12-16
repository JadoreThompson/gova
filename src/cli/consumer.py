import asyncio

import click
import discord

from config import (
    DISCORD_BOT_TOKEN,
    KAFKA_CHANNEL_MESSAGES_GROUP_ID,
    KAFKA_CHANNEL_MESSAGES_TOPIC,
)
from event.kafka import AIOKafkaConsumerFactory
from event.publisher import AIOKafkaEventPublisher
from moderator.adapter.discord import DiscordAdapter
from moderator.adapter.twitch import TwitchAdapter
from moderator.service.consumer import ChannelMessageConsumer
from moderator.registry import ModeratorRegistry
from moderator.service.moderator import ModeratorService
from social_media.twitch.client import TwitchClientFactory


async def _run_consumer(batch_size: int, interval: float) -> None:
    event_publisher = AIOKafkaEventPublisher()
    moderator_service = ModeratorService(event_publisher)
    registry = ModeratorRegistry()
    discord_client = discord.Client(intents=discord.Intents.default())
    twitch_client = TwitchClientFactory.create()
    kafka_consumer = AIOKafkaConsumerFactory.create(
        KAFKA_CHANNEL_MESSAGES_TOPIC, group_id=KAFKA_CHANNEL_MESSAGES_GROUP_ID, auto_offset_reset="earliest"
    )

    await discord_client.login(DISCORD_BOT_TOKEN)
    await kafka_consumer.start()
    try:
        consumer = ChannelMessageConsumer(
            registry=registry,
            moderator_service=moderator_service,
            event_publisher=event_publisher,
            discord_adapter=DiscordAdapter(discord_client),
            twitch_adapter=TwitchAdapter(client=twitch_client),
            batch_size=batch_size,
            interval=interval,
            kafka_consumer=kafka_consumer,
        )
        await consumer.run()
    finally:
        await discord_client.close()
        await kafka_consumer.stop()


@click.command(name="channel-messages")
@click.option(
    "--batch-size", type=click.IntRange(min=1), default=100, show_default=True
)
@click.option(
    "--interval",
    type=click.FloatRange(min=0, min_open=True),
    default=1.0,
    show_default=True,
)
def channel_messages(batch_size: int, interval: float) -> None:
    asyncio.run(_run_consumer(batch_size, interval))
