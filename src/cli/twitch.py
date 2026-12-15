import asyncio

import click

from auth.service.twitch.eventsub import TwitchEventSubService
from auth.service.twitch.subscription import TwitchSubscriptionService
from auth.service.twitch.subscription_consumer import TwitchSubscriptionConsumer
from config import (
    KAFKA_TWITCH_EVENTS_GROUP_ID,
    KAFKA_TWITCH_EVENTS_TOPIC,
    TWITCH_APP_ACCESS_TOKEN,
    TWITCH_BOT_ID,
    TWITCH_CLIENT_ID,
)
from event.kafka import AIOKafkaConsumerFactory


async def _run_twitch_consumer(batch_size: int, interval: float) -> None:
    kafka_consumer = AIOKafkaConsumerFactory.create(
        KAFKA_TWITCH_EVENTS_TOPIC,
        KAFKA_TWITCH_EVENTS_GROUP_ID,
        auto_offset_reset="earliest",
    )
    eventsub_service = TwitchEventSubService(
        app_token=TWITCH_APP_ACCESS_TOKEN,
        bot_id=TWITCH_BOT_ID,
        client_id=TWITCH_CLIENT_ID,
    )
    consumer = TwitchSubscriptionConsumer(
        kafka_consumer,
        eventsub_service,
        TwitchSubscriptionService(),
        batch_size=batch_size,
        interval=interval,
    )
    await consumer.run()


@click.group(name="twitch")
def twitch():
    pass


@twitch.command(name="consumer")
@click.option("--batch-size", type=click.IntRange(min=1), default=100, show_default=True)
@click.option(
    "--interval",
    type=click.FloatRange(min=0, min_open=True),
    default=1.0,
    show_default=True,
)
def consumer(batch_size: int, interval: float) -> None:
    asyncio.run(_run_twitch_consumer(batch_size, interval))
