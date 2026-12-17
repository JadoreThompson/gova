import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from moderator.conversation.manager import ConversationManager
from moderator.service.discord import DiscordModeratorService
from moderator.service.twitch import TwitchModeratorService

GUILD_ID = 111
CHANNEL_ID = 222
MESSAGE_ID = 333
AUTHOR_ID = 444
BROADCASTER_ID = "b-111"
TWITCH_MESSAGE_ID = "msg-1"
CHATTER_ID = "u-444"


def make_publisher() -> MagicMock:
    publisher = MagicMock()
    publisher.publish = AsyncMock()
    return publisher


def make_discord_service(publisher, **kw) -> DiscordModeratorService:
    return DiscordModeratorService(
        id=uuid.uuid4(),
        conversation_manager=ConversationManager(),
        guild_id=GUILD_ID,
        policy="Be nice.",
        event_publisher=publisher,
        **kw,
    )


def make_twitch_service(publisher, **kw) -> TwitchModeratorService:
    return TwitchModeratorService(
        id=uuid.uuid4(),
        channel_id=BROADCASTER_ID,
        policy="Be nice.",
        event_publisher=publisher,
        **kw,
    )


def make_discord_message() -> MagicMock:
    """discord.Message stand-in whose platform calls are all mocks."""
    message = MagicMock()
    message.id = MESSAGE_ID
    message.guild.id = GUILD_ID
    message.channel.id = CHANNEL_ID
    message.author.id = AUTHOR_ID
    message.reply = AsyncMock()
    message.author.timeout = AsyncMock()
    message.guild.kick = AsyncMock()
    return message


def make_twitch_message() -> SimpleNamespace:
    return SimpleNamespace(
        id=TWITCH_MESSAGE_ID,
        text="hello",
        timestamp=None,
        broadcaster=SimpleNamespace(id=BROADCASTER_ID, name="caster"),
        chatter=SimpleNamespace(id=CHATTER_ID, name="chatter", display_name="Chatter"),
        reply=None,
    )
