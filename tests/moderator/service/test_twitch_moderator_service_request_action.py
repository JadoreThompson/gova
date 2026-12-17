import pytest

from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from moderator.action.base import SYSTEM_REQUESTER
from moderator.action.setting import ActionSettings
from moderator.action.twitch import TwitchActionType, TwitchBanAction
from moderator.event import TwitchActionRequestedEvent

from .util import (
    BROADCASTER_ID,
    CHATTER_ID,
    TWITCH_MESSAGE_ID,
    make_publisher,
    make_twitch_message,
    make_twitch_service,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_request_action_publishes_action_requested_as_system():
    publisher = make_publisher()
    service = make_twitch_service(publisher)
    action = TwitchBanAction(user_id=CHATTER_ID, reason="spam")

    await service.request_action(action, make_twitch_message())

    [call] = publisher.publish.await_args_list
    event, topic, _ = call.args
    assert topic == KAFKA_MODERATOR_ACTIONS_TOPIC
    assert isinstance(event, TwitchActionRequestedEvent)
    assert event.moderator_id == service.id
    assert event.action == action
    assert event.requester == SYSTEM_REQUESTER
    assert event.requires_approval is False
    assert event.execution_context() == {
        "broadcaster_id": BROADCASTER_ID,
        "message_id": TWITCH_MESSAGE_ID,
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_request_action_flags_actions_requiring_approval():
    publisher = make_publisher()
    service = make_twitch_service(
        publisher,
        action_configs={TwitchActionType.BAN: ActionSettings(requires_approval=True)},
    )

    await service.request_action(
        TwitchBanAction(user_id=CHATTER_ID), make_twitch_message()
    )

    assert publisher.publish.await_args.args[0].requires_approval is True
