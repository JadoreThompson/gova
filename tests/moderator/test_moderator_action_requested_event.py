import json
import uuid

import pytest
from pydantic import ValidationError

from moderator.action.base import SYSTEM_REQUESTER
from moderator.action.discord import DiscordKickAction, DiscordReplyAction
from moderator.action.twitch import TwitchBanAction, TwitchTimeoutAction
from moderator.enums import ModeratorPlatform
from moderator.event import (
    DiscordActionRequestedEvent,
    ModeratorEventType,
    TwitchActionRequestedEvent,
    parse_action_requested_event,
    parse_moderator_event,
)

from .action.util import (
    BROADCASTER_ID,
    CHANNEL_ID,
    GUILD_ID,
    MESSAGE_ID,
    TWITCH_MESSAGE_ID,
    make_discord_event,
    make_twitch_event,
)


def test_discord_event_round_trips_with_requester_and_context():
    requester = str(uuid.uuid4())
    event = make_discord_event(
        uuid.uuid4(),
        action=DiscordReplyAction(content="hi"),
        requester=requester,
    )

    parsed = parse_action_requested_event(event.model_dump_json())

    assert isinstance(parsed, DiscordActionRequestedEvent)
    assert parsed == event
    assert parsed.type == ModeratorEventType.ACTION_REQUESTED
    assert parsed.requester == requester
    assert parsed.execution_context() == {
        "guild_id": GUILD_ID,
        "channel_id": CHANNEL_ID,
        "message_id": MESSAGE_ID,
    }


def test_twitch_event_round_trips_with_context():
    event = make_twitch_event(
        uuid.uuid4(), action=TwitchTimeoutAction(user_id="u", duration=60)
    )

    parsed = parse_action_requested_event(event.model_dump_json())

    assert isinstance(parsed, TwitchActionRequestedEvent)
    assert isinstance(parsed.action, TwitchTimeoutAction)
    assert parsed.requester == SYSTEM_REQUESTER
    assert parsed.execution_context() == {
        "broadcaster_id": BROADCASTER_ID,
        "message_id": TWITCH_MESSAGE_ID,
    }


def test_serialized_event_keeps_context_out_of_the_action():
    payload = json.loads(make_discord_event(uuid.uuid4()).model_dump_json())

    assert payload["type"] == "action_requested"
    assert payload["platform"] == "discord"
    assert payload["requester"] == SYSTEM_REQUESTER
    assert payload["requires_approval"] is False
    assert {"guild_id", "channel_id", "message_id"} <= payload.keys()
    assert set(payload["action"]) == {"id", "timestamp", "type", "user_id"}


@pytest.mark.parametrize(
    "fields",
    [
        set(DiscordKickAction.model_fields),
        set(DiscordReplyAction.model_fields),
        set(TwitchBanAction.model_fields),
    ],
)
def test_action_models_hold_no_execution_context(fields):
    assert not fields & {
        "guild_id",
        "channel_id",
        "message_id",
        "broadcaster_id",
        "reply_to",
    }


def test_platform_selects_the_action_union():
    payload = json.loads(make_twitch_event(uuid.uuid4()).model_dump_json())
    payload["platform"] = ModeratorPlatform.DISCORD.value

    # A Twitch ban is not a Discord action, and Discord context is missing.
    with pytest.raises(ValidationError):
        parse_action_requested_event(json.dumps(payload))


def test_event_requires_a_requester():
    payload = json.loads(make_discord_event(uuid.uuid4()).model_dump_json())
    del payload["requester"]

    with pytest.raises(ValidationError):
        parse_action_requested_event(json.dumps(payload))


def test_moderator_event_parser_resolves_action_requested_events():
    event = make_twitch_event(uuid.uuid4(), requires_approval=True)

    parsed = parse_moderator_event(event.model_dump_json())

    assert isinstance(parsed, TwitchActionRequestedEvent)
    assert parsed.requires_approval is True
