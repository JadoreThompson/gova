from enum import Enum
from typing import Annotated, Literal

from pydantic import Field

from .base import BaseAction


class TwitchActionType(str, Enum):
    REPLY = "reply"
    TIMEOUT = "timeout"
    BAN = "ban"


# Action models only carry action parameters. The channel (broadcaster) and the
# target message are execution context and travel on the ACTION_REQUESTED
# event instead.
class TwitchReplyAction(BaseAction):
    type: Literal[TwitchActionType.REPLY] = Field(TwitchActionType.REPLY, frozen=True)
    content: str = Field(
        ..., description="The public reply to post in the channel chat."
    )


class TwitchTimeoutAction(BaseAction):
    type: Literal[TwitchActionType.TIMEOUT] = Field(
        TwitchActionType.TIMEOUT, frozen=True
    )
    user_id: str = Field(
        ..., description="The id of the target message author to timeout."
    )
    duration: int = Field(
        ..., description="Timeout duration in seconds (1 to 1209600)."
    )
    reason: str | None = Field(None, description="Optional reason for the timeout.")


class TwitchBanAction(BaseAction):
    type: Literal[TwitchActionType.BAN] = Field(TwitchActionType.BAN, frozen=True)
    user_id: str = Field(
        ..., description="The id of the target message author to ban."
    )
    reason: str | None = Field(None, description="Optional reason for the ban.")


TwitchAction = Annotated[
    TwitchReplyAction | TwitchTimeoutAction | TwitchBanAction,
    Field(discriminator="type"),
]
