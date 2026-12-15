import json
import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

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


TwitchSubscriptionEvent = (
    TwitchSubscriptionRequestedEvent | TwitchSubscriptionCancelRequestedEvent
)

_CANCEL_TYPES = {
    "cancel",
    "cancel_requested",
    "subscription_cancel",
    "subscription_cancel_requested",
    "twitch_subscription_cancel_requested",
}


def parse_twitch_subscription_event(
    payload: bytes | str,
) -> TwitchSubscriptionEvent:
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8")
    data: dict[str, Any] = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("Twitch subscription event must be a JSON object")

    raw_type = data.get("type")
    if raw_type in _CANCEL_TYPES or (
        isinstance(raw_type, str) and "cancel" in raw_type
    ):
        data["type"] = TwitchEventType.CANCEL_REQUESTED.value
        return TwitchSubscriptionCancelRequestedEvent.model_validate(data)

    data["type"] = TwitchEventType.REQUESTED.value
    return TwitchSubscriptionRequestedEvent.model_validate(data)
