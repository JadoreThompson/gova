import asyncio

import click
import discord

from config import (
    DISCORD_BOT_TOKEN,
    KAFKA_MODERATOR_ACTIONS_DLQ_TOPIC,
    KAFKA_MODERATOR_ACTIONS_GROUP_ID,
    KAFKA_MODERATOR_ACTIONS_RETRY_TOPIC,
    KAFKA_MODERATOR_ACTIONS_TOPIC,
    MODERATOR_ACTION_MAX_ATTEMPTS,
)
from event.dlq import DeadLetterRouter
from event.kafka import AIOKafkaConsumerFactory
from event.publisher import AIOKafkaEventPublisher
from moderator.enums import ModeratorPlatform
from moderator.executor.discord import DiscordActionExecutor
from moderator.executor.twitch import TwitchActionExecutor
from moderator.service.action import ModeratorActionService
from moderator.service.action_consumer import ActionEventConsumer
from moderator.service.audit import ModeratorActionAuditService
from moderator.service.moderator import ModeratorService
from social_media.twitch.client import TwitchClientFactory


async def _run_action_consumer(batch_size: int, interval: float) -> None:
    event_publisher = AIOKafkaEventPublisher()
    audit_service = ModeratorActionAuditService()
    discord_client = discord.Client(intents=discord.Intents.default())
    twitch_client = TwitchClientFactory.create()
    kafka_consumer = AIOKafkaConsumerFactory.create(
        (KAFKA_MODERATOR_ACTIONS_TOPIC, KAFKA_MODERATOR_ACTIONS_RETRY_TOPIC),
        group_id=KAFKA_MODERATOR_ACTIONS_GROUP_ID,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
    )

    await discord_client.login(DISCORD_BOT_TOKEN)
    await kafka_consumer.start()
    try:
        consumer = ActionEventConsumer(
            kafka_consumer=kafka_consumer,
            executors={
                ModeratorPlatform.DISCORD: DiscordActionExecutor(discord_client),
                ModeratorPlatform.TWITCH: TwitchActionExecutor(twitch_client),
            },
            action_service=ModeratorActionService(
                ModeratorService(event_publisher), audit_service, event_publisher
            ),
            audit_service=audit_service,
            dead_letter_router=DeadLetterRouter(
                event_publisher,
                retry_topic=KAFKA_MODERATOR_ACTIONS_RETRY_TOPIC,
                dlq_topic=KAFKA_MODERATOR_ACTIONS_DLQ_TOPIC,
                max_attempts=MODERATOR_ACTION_MAX_ATTEMPTS,
            ),
            batch_size=batch_size,
            interval=interval,
        )
        await consumer.run()
    finally:
        await discord_client.close()
        await twitch_client.close()
        await kafka_consumer.stop()


@click.command(name="actions")
@click.option(
    "--batch-size", type=click.IntRange(min=1), default=100, show_default=True
)
@click.option(
    "--interval",
    type=click.FloatRange(min=0, min_open=True),
    default=1.0,
    show_default=True,
)
def actions(batch_size: int, interval: float) -> None:
    """Executes requested moderator actions."""
    asyncio.run(_run_action_consumer(batch_size, interval))
