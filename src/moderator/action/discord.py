from enum import Enum
from typing import Annotated, Literal

from pydantic import Field
from .base import BaseAction


class DiscordActionType(str, Enum):
    REPLY = "reply"
    KICK = "kick"
    TIMEOUT = "timeout"


# Action models only carry action parameters. Where the action happens (guild,
# channel, target message) is execution context and travels on the
# ACTION_REQUESTED event instead.
class DiscordReplyAction(BaseAction):
    type: Literal[DiscordActionType.REPLY] = Field(DiscordActionType.REPLY, frozen=True)
    content: str = Field(
        ..., description="The public reply to post under the target message."
    )


class DiscordKickAction(BaseAction):
    type: Literal[DiscordActionType.KICK] = Field(DiscordActionType.KICK, frozen=True)
    user_id: int = Field(
        ..., description="The id of the target message author to kick."
    )


class DiscordTimeoutAction(BaseAction):
    type: Literal[DiscordActionType.TIMEOUT] = Field(
        DiscordActionType.TIMEOUT, frozen=True
    )
    user_id: int = Field(
        ..., description="The id of the target message author to timeout."
    )
    duration: int = Field(
        ..., description="Timeout duration in seconds (60 to 604800)."
    )  # Duration in seconds


DiscordAction = Annotated[
    DiscordReplyAction | DiscordKickAction | DiscordTimeoutAction,
    Field(discriminator="type"),
]
