import uuid
from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from lib.util import get_datetime
from moderator.action.discord import DiscordAction
from moderator.action.enums import ActionStatus
from moderator.action.twitch import TwitchAction
from moderator.enums import ModeratorPlatform


class ModeratorEventType(str, Enum):
    ACTION = "action"
    ACTION_REQUEST = "action_request"
    STARTED = "started"
    STOPPED = "stopped"
    START = "start"
    STOP = "stop"
    PING = "ping"
    PONG = "pong"
    POLICY_UPDATED = "policy_updated"


class ModeratorEvent(BaseModel):
    moderator_id: uuid.UUID
    timestamp: datetime = Field(default_factory=get_datetime)


_discord_action_adapter = TypeAdapter(DiscordAction)
_twitch_action_adapter = TypeAdapter(TwitchAction)


class ModeratorActionProposal(BaseModel):
    """An action proposed by a moderator evaluation before event metadata."""

    platform: ModeratorPlatform = ModeratorPlatform.DISCORD
    action: DiscordAction | TwitchAction
    message_id: str | int
    platform_user_id: str | None = None
    reason: str | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = True

    @model_validator(mode="before")
    @classmethod
    def _coerce_action_for_platform(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if "action" not in data:
            return data

        platform_value = data.get("platform", ModeratorPlatform.DISCORD)
        try:
            platform = (
                platform_value
                if isinstance(platform_value, ModeratorPlatform)
                else ModeratorPlatform(platform_value)
            )
        except ValueError:
            platform = ModeratorPlatform.DISCORD

        adapter = (
            _twitch_action_adapter
            if platform == ModeratorPlatform.TWITCH
            else _discord_action_adapter
        )
        coerced = dict(data)
        coerced["action"] = adapter.validate_python(data["action"])
        return coerced


class ModeratorActionEvent(ModeratorActionProposal, ModeratorEvent):
    type: Literal[ModeratorEventType.ACTION] = ModeratorEventType.ACTION
    action_id: uuid.UUID
    platform_community_id: str = ""
    status: ActionStatus = ActionStatus.AWAITING_APPROVAL
    error_msg: str | None = None
    executed_at: datetime | None = None


class ModeratorActionRequestEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.ACTION_REQUEST] = (
        ModeratorEventType.ACTION_REQUEST
    )
    action_id: uuid.UUID
    approved_by: uuid.UUID | None = None


class ModeratorStartEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.START] = ModeratorEventType.START


class ModeratorStartedEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.STARTED] = ModeratorEventType.STARTED


class ModeratorStopEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.STOP] = ModeratorEventType.STOP


class ModeratorStoppedEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.STOPPED] = ModeratorEventType.STOPPED


class ModeratorPingEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.PING] = ModeratorEventType.PING


class ModeratorPongEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.PONG] = ModeratorEventType.PONG


class ModeratorPolicyUpdatedEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.POLICY_UPDATED] = (
        ModeratorEventType.POLICY_UPDATED
    )


ModeratorInboundEvent = Annotated[
    ModeratorStartEvent | ModeratorStopEvent | ModeratorPingEvent | ModeratorPongEvent,
    Field(discriminator="type"),
]

ModeratorEventUnion = Annotated[
    (
        ModeratorActionEvent
        | ModeratorActionRequestEvent
        | ModeratorStartEvent
        | ModeratorStartedEvent
        | ModeratorStopEvent
        | ModeratorStoppedEvent
        | ModeratorPingEvent
        | ModeratorPongEvent
        | ModeratorPolicyUpdatedEvent
    ),
    Field(discriminator="type"),
]

moderator_inbound_event_adapter = TypeAdapter(ModeratorEventUnion)


def parse_moderator_event(payload: bytes | str) -> ModeratorEventUnion:
    return moderator_inbound_event_adapter.validate_json(payload)
