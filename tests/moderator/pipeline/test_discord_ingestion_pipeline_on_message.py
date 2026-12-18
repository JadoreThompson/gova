from datetime import UTC, datetime
from unittest.mock import MagicMock

import discord
import pytest

from moderator.enums import ModeratorPlatform
from moderator.service.schema import ChannelMessage


@pytest.mark.asyncio(loop_scope="session")
async def test_on_message_publishes_platform_agnostic_message(
    pipeline, discord_client, event_publisher
):
    guild = MagicMock(spec=discord.Guild)
    guild.id = 123
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 456
    author = MagicMock(spec=discord.Member)
    author.id = 789
    author.name = "alice"
    message = MagicMock(spec=discord.Message)
    message.id = 101112
    message.guild = guild
    message.channel = channel
    message.author = author
    message.content = "hello world"
    message.reference = None
    message.created_at = datetime(2026, 1, 1, tzinfo=UTC)

    await discord_client.on_message(message)

    event_publisher.publish_channel_message.assert_awaited_once_with(
        ChannelMessage(
            content="hello world",
            platform=ModeratorPlatform.DISCORD,
            platform_community_id="123",
            message_id="101112",
            author_id="789",
            timestamp=datetime(2026, 1, 1, tzinfo=UTC),
            metadata={
                "guild_id": "123",
                "channel_id": "456",
                "reply_to_message_id": None,
                "author_name": "alice",
            },
        )
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_on_message_ignores_direct_message(pipeline, discord_client, event_publisher):
    message = MagicMock(spec=discord.Message)
    message.guild = None

    await discord_client.on_message(message)

    event_publisher.publish_channel_message.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_on_message_ignores_own_messages(pipeline, discord_client, event_publisher):
    message = MagicMock(spec=discord.Message)
    message.guild = MagicMock(spec=discord.Guild)
    message.author = MagicMock(spec=discord.Member)
    message.author.id = discord_client.user.id

    await discord_client.on_message(message)

    event_publisher.publish_channel_message.assert_not_awaited()
