from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from moderator.enums import ModeratorPlatform
from moderator.pipeline.twitch import TwitchIngestionPipeline
from moderator.service.schema import ChannelMessage


class FakeTwitchClient:
    def __init__(self) -> None:
        self.listeners = {}
        self.start = AsyncMock()
        self.bot_id = "bot-1"

    def add_listener(self, listener, *, event=None):
        self.listeners[event] = listener


def _make_chat_message(*, reply=None, chatter_id="chatter-1"):
    timestamp = datetime(2026, 1, 2, tzinfo=UTC)
    return SimpleNamespace(
        id="message-1",
        text="hello twitch",
        timestamp=timestamp,
        broadcaster=SimpleNamespace(id="broadcaster-1", name="streamer"),
        chatter=SimpleNamespace(
            id=chatter_id,
            name="alice",
            display_name="Alice",
        ),
        reply=reply,
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_on_chat_message_publishes_platform_agnostic_message():
    client = FakeTwitchClient()
    event_publisher = MagicMock()
    event_publisher.publish_channel_message = AsyncMock()
    pipeline = TwitchIngestionPipeline(
        client=client,
        event_publisher=event_publisher
    )
    await pipeline.run()
    on_chat_message = client.listeners["event_message"]

    await on_chat_message(_make_chat_message())

    event_publisher.publish_channel_message.assert_awaited_once_with(
        ChannelMessage(
            content="hello twitch",
            platform=ModeratorPlatform.TWITCH,
            platform_community_id="broadcaster-1",
            message_id="message-1",
            author_id="chatter-1",
            timestamp=datetime(2026, 1, 2, tzinfo=UTC),
            metadata={
                "broadcaster_id": "broadcaster-1",
                "broadcaster_login": "streamer",
                "chatter_id": "chatter-1",
                "chatter_login": "alice",
                "reply_to_message_id": None,
                "author_name": "Alice",
            },
        )
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_on_chat_message_includes_reply_parent():
    client = FakeTwitchClient()
    event_publisher = MagicMock()
    event_publisher.publish_channel_message = AsyncMock()
    pipeline = TwitchIngestionPipeline(
        client=client,
        event_publisher=event_publisher
    )
    await pipeline.run()
    on_chat_message = client.listeners["event_message"]
    reply = SimpleNamespace(parent_message_id="parent-1")

    await on_chat_message(_make_chat_message(reply=reply))

    published = event_publisher.publish_channel_message.await_args.args[0]
    assert published.metadata["reply_to_message_id"] == "parent-1"


@pytest.mark.asyncio(loop_scope="session")
async def test_on_chat_message_ignores_bot_messages():
    client = FakeTwitchClient()
    event_publisher = MagicMock()
    event_publisher.publish_channel_message = AsyncMock()
    pipeline = TwitchIngestionPipeline(
        client=client,
        event_publisher=event_publisher
    )
    await pipeline.run()
    on_chat_message = client.listeners["event_message"]

    await on_chat_message(_make_chat_message(chatter_id=client.bot_id))

    event_publisher.publish_channel_message.assert_not_awaited()
