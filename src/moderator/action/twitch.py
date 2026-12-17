from enum import Enum
from typing import Annotated, Literal

from pydantic import Field

from .base import BaseAction


class TwitchActionType(str, Enum):
    REPLY = "reply"
    TIMEOUT = "timeout"
    BAN = "ban"

# TODO: Remove reply_to
class TwitchReplyAction(BaseAction):
    type: Literal[TwitchActionType.REPLY] = Field(TwitchActionType.REPLY, frozen=True)
    broadcaster_id: str
    message_id: str
    content: str = Field(
        ..., description="The public reply to post in the channel chat."
    )
    reply_to: str = Field(
        ..., description="The id of the target message to reply to."
    )


class TwitchTimeoutAction(BaseAction):
    type: Literal[TwitchActionType.TIMEOUT] = Field(
        TwitchActionType.TIMEOUT, frozen=True
    )
    broadcaster_id: str
    message_id: str
    user_id: str = Field(
        ..., description="The id of the target message author to timeout."
    )
    duration: int = Field(
        ..., description="Timeout duration in seconds (1 to 1209600)."
    )
    reason: str | None = Field(None, description="Optional reason for the timeout.")


class TwitchBanAction(BaseAction):
    type: Literal[TwitchActionType.BAN] = Field(TwitchActionType.BAN, frozen=True)
    broadcaster_id: str
    message_id: str
    user_id: str = Field(
        ..., description="The id of the target message author to ban."
    )
    reason: str | None = Field(None, description="Optional reason for the ban.")


TwitchAction = Annotated[
    TwitchReplyAction | TwitchTimeoutAction | TwitchBanAction,
    Field(discriminator="type"),
]
