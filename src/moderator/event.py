import uuid
from datetime import datetime
from enum import Enum
from typing import Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from lib.util import get_datetime
from moderator.action.discord import DiscordAction
from moderator.action.twitch import TwitchAction
from moderator.enums import ModeratorPlatform


class ModeratorEventType(str, Enum):
    ACTION = "action"
    ACTION_REQUESTED = "action_requested"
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


class ModeratorActionEvent(ModeratorEvent):
    type: Literal[ModeratorEventType.ACTION] = ModeratorEventType.ACTION
    platform: ModeratorPlatform = ModeratorPlatform.DISCORD
    action: DiscordAction | TwitchAction
    message_id: str | int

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


class ModeratorActionRequestedEvent(ModeratorEvent):
    """Requests execution of a moderator action.

    ``action`` only holds the action parameters; the execution context needed
    to perform it lives in the platform-specific fields listed in
    ``context_fields`` and is handed to the platform executor separately.
    """

    type: Literal[ModeratorEventType.ACTION_REQUESTED] = (
        ModeratorEventType.ACTION_REQUESTED
    )
    # A user id when requested through the API, "system" for runtime actions.
    requester: str
    requires_approval: bool = False

    context_fields: ClassVar[tuple[str, ...]] = ()

    def execution_context(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.context_fields}


class DiscordActionRequestedEvent(ModeratorActionRequestedEvent):
    platform: Literal[ModeratorPlatform.DISCORD] = ModeratorPlatform.DISCORD
    action: DiscordAction
    guild_id: int
    channel_id: int
    message_id: int

    context_fields: ClassVar[tuple[str, ...]] = (
        "guild_id",
        "channel_id",
        "message_id",
    )


class TwitchActionRequestedEvent(ModeratorActionRequestedEvent):
    platform: Literal[ModeratorPlatform.TWITCH] = ModeratorPlatform.TWITCH
    action: TwitchAction
    broadcaster_id: str
    message_id: str

    context_fields: ClassVar[tuple[str, ...]] = ("broadcaster_id", "message_id")


ActionRequestedEvent = Annotated[
    DiscordActionRequestedEvent | TwitchActionRequestedEvent,
    Field(discriminator="platform"),
]

action_requested_event_adapter = TypeAdapter(ActionRequestedEvent)


def parse_action_requested_event(payload: bytes | str) -> ActionRequestedEvent:
    return action_requested_event_adapter.validate_json(payload)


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
        | ActionRequestedEvent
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
