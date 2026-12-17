import asyncio

import click
import discord

from config import (
    DISCORD_BOT_TOKEN,
    KAFKA_MODERATOR_ACTIONS_GROUP_ID,
    KAFKA_MODERATOR_ACTIONS_TOPIC,
    KAFKA_MODERATOR_ACTION_REQUESTS_TOPIC,
)
from event.kafka import AIOKafkaConsumerFactory
from event.publisher import AIOKafkaEventPublisher
from moderator.action.consumer import ModeratorActionConsumer
from moderator.action.service import ModeratorActionService
from moderator.adapter.discord_executor import DiscordActionExecutor
from moderator.adapter.twitch_executor import TwitchActionExecutor
from social_media.twitch.client import TwitchClientFactory


async def _run_action_consumer(batch_size: int, interval: float) -> None:
    event_publisher = AIOKafkaEventPublisher()
    action_service = ModeratorActionService(event_publisher)
    discord_client = discord.Client(intents=discord.Intents.default())
    twitch_client = TwitchClientFactory.create()
    kafka_consumer = AIOKafkaConsumerFactory.create(
        (
            KAFKA_MODERATOR_ACTIONS_TOPIC,
            KAFKA_MODERATOR_ACTION_REQUESTS_TOPIC,
        ),
        group_id=KAFKA_MODERATOR_ACTIONS_GROUP_ID,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
    )

    await discord_client.login(DISCORD_BOT_TOKEN)
    await kafka_consumer.start()
    try:
        consumer = ModeratorActionConsumer(
            kafka_consumer=kafka_consumer,
            action_service=action_service,
            discord_executor=DiscordActionExecutor(discord_client),
            twitch_executor=TwitchActionExecutor(twitch_client),
            batch_size=batch_size,
            interval=interval,
        )
        await consumer.run()
    finally:
        await discord_client.close()
        await kafka_consumer.stop()


@click.command(name="moderator-actions")
@click.option(
    "--batch-size", type=click.IntRange(min=1), default=100, show_default=True
)
@click.option(
    "--interval",
    type=click.FloatRange(min=0, min_open=True),
    default=1.0,
    show_default=True,
)
def moderator_actions(batch_size: int, interval: float) -> None:
    asyncio.run(_run_action_consumer(batch_size, interval))
