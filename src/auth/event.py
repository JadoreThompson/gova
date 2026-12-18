import uuid
from datetime import datetime
from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

from lib.util import get_datetime


class TwitchEventType(str, Enum):
    REQUESTED = "requested"
    CANCEL_REQUESTED = "cancel_requested"


class TwitchSubscriptionRequestedEvent(BaseModel):
    type: Literal[TwitchEventType.REQUESTED] = TwitchEventType.REQUESTED
    platform_token_id: uuid.UUID
    timestamp: datetime = Field(default_factory=get_datetime)


class TwitchSubscriptionCancelRequestedEvent(BaseModel):
    type: Literal[TwitchEventType.CANCEL_REQUESTED] = (
        TwitchEventType.CANCEL_REQUESTED
    )
    platform_token_id: uuid.UUID
    timestamp: datetime = Field(default_factory=get_datetime)


class DiscordEventType(str, Enum):
    CONNECTION_REMOVED = "connection_removed"


class DiscordConnectionRemovedEvent(BaseModel):
    type: Literal[DiscordEventType.CONNECTION_REMOVED] = (
        DiscordEventType.CONNECTION_REMOVED
    )
    user_id: uuid.UUID
    platform_token_id: uuid.UUID
    platform_user_id: str | None = None
    platform_login: str | None = None
    timestamp: datetime = Field(default_factory=get_datetime)


DiscordDisconnectedEvent = DiscordConnectionRemovedEvent


TwitchSubscriptionEvent = Annotated[
    TwitchSubscriptionRequestedEvent | TwitchSubscriptionCancelRequestedEvent,
    Field(discriminator="type"),
]

twitch_subscription_event_adapter = TypeAdapter(TwitchSubscriptionEvent)


def parse_twitch_subscription_event(
    payload: bytes | str,
) -> TwitchSubscriptionEvent:
    return twitch_subscription_event_adapter.validate_json(payload)
