import asyncio

import click
import discord

from config import DISCORD_BOT_TOKEN
from moderator.adapter.discord import DiscordAdapter
from moderator.consumer import ChannelMessageConsumer
from moderator.registry import ModeratorRegistry


async def _run_consumer(batch_size: int, interval: float) -> None:
    registry = ModeratorRegistry()
    discord_client = discord.Client(intents=discord.Intents.default())

    await discord_client.login(DISCORD_BOT_TOKEN)
    try:
        consumer = ChannelMessageConsumer(
            registry=registry,
            discord_adapter=DiscordAdapter(discord_client),
            batch_size=batch_size,
            interval=interval,
        )
        await consumer.run()
    finally:
        await discord_client.close()


@click.command(name="channel-messages")
@click.option("--batch-size", type=click.IntRange(min=1), default=100, show_default=True)
@click.option(
    "--interval",
    type=click.FloatRange(min=0, min_open=True),
    default=1.0,
    show_default=True,
)
def channel_messages(batch_size: int, interval: float) -> None:
    asyncio.run(_run_consumer(batch_size, interval))
