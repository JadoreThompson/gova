from datetime import datetime
from typing import Any

import discord
from pydantic import BaseModel, Field

from moderator.enums import ModeratorPlatform


class ChannelMessage(BaseModel):
    """Platform-agnostic representation of a message received from a platform."""

    content: str
    platform: ModeratorPlatform
    platform_community_id: str
    message_id: str
    author_id: str
    timestamp: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_discord_message(cls, message: discord.Message) -> "ChannelMessage":
        if message.guild is None:
            raise ValueError(
                f"Cannot transform Discord message {message.id} without a guild"
            )

        reference = message.reference
        reply_to = (
            str(reference.message_id)
            if reference is not None and reference.message_id is not None
            else None
        )
        return cls(
            content=message.content,
            platform=ModeratorPlatform.DISCORD,
            platform_community_id=str(message.guild.id),
            message_id=str(message.id),
            author_id=str(message.author.id),
            timestamp=message.created_at,
            metadata={
                "guild_id": str(message.guild.id),
                "channel_id": str(message.channel.id),
                "reply_to_message_id": reply_to,
                "author_name": getattr(message.author, "name", None),
            },
        )
