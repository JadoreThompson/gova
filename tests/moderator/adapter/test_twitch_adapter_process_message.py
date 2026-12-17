from unittest.mock import AsyncMock, MagicMock

import pytest

from lib.util import get_datetime
from moderator.adapter.twitch import ResolvedTwitchMessage, TwitchAdapter
from moderator.enums import ModeratorPlatform
from moderator.service.schema import ChannelMessage
from moderator.service.twitch import TwitchModeratorService


def _channel_message(**metadata) -> ChannelMessage:
    return ChannelMessage(
        content="hello",
        platform=ModeratorPlatform.TWITCH,
        platform_community_id="b-1",
        message_id="m-1",
        author_id="u-1",
        timestamp=get_datetime(),
        metadata={"broadcaster_id": "b-1", "chatter_login": "chatter", **metadata},
    )


def _moderator() -> MagicMock:
    moderator = MagicMock(spec=TwitchModeratorService)
    moderator.process_message = AsyncMock()
    return moderator


@pytest.mark.asyncio(loop_scope="session")
async def test_process_message_hands_a_read_only_message_to_the_moderator():
    moderator = _moderator()

    await TwitchAdapter().process_message(
        _channel_message(reply_to_message_id="parent"), moderator
    )

    [message] = moderator.process_message.await_args.args
    assert isinstance(message, ResolvedTwitchMessage)
    assert message.id == "m-1"
    assert message.broadcaster.id == "b-1"
    assert message.chatter.id == "u-1"
    assert message.reply.parent_message_id == "parent"
    # Actions are executed by ActionEventConsumer only.
    for capability in ("respond", "timeout", "ban"):
        assert not hasattr(message, capability)
        assert not hasattr(message.chatter, capability)


@pytest.mark.asyncio(loop_scope="session")
async def test_process_message_requires_a_broadcaster_id():
    message = _channel_message()
    message.metadata.pop("broadcaster_id")

    with pytest.raises(ValueError, match="broadcaster_id"):
        await TwitchAdapter().process_message(message, _moderator())


@pytest.mark.asyncio(loop_scope="session")
async def test_process_message_rejects_other_moderators():
    with pytest.raises(TypeError):
        await TwitchAdapter().process_message(_channel_message(), MagicMock())
