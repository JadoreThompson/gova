import pytest

from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from moderator.action.base import SYSTEM_REQUESTER
from moderator.action.discord import (
    DiscordActionType,
    DiscordKickAction,
    DiscordReplyAction,
)
from moderator.action.setting import ActionSettings
from moderator.event import DiscordActionRequestedEvent

from .util import (
    CHANNEL_ID,
    GUILD_ID,
    MESSAGE_ID,
    make_discord_message,
    make_discord_service,
    make_publisher,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_request_action_publishes_action_requested_as_system():
    publisher = make_publisher()
    service = make_discord_service(publisher)
    message = make_discord_message()
    action = DiscordReplyAction(content="Please be nice.")

    await service.request_action(action, message)

    [call] = publisher.publish.await_args_list
    event, topic, _ = call.args
    assert topic == KAFKA_MODERATOR_ACTIONS_TOPIC
    assert isinstance(event, DiscordActionRequestedEvent)
    assert event.moderator_id == service.id
    assert event.action == action
    assert event.requester == SYSTEM_REQUESTER
    assert event.requires_approval is False
    assert event.execution_context() == {
        "guild_id": GUILD_ID,
        "channel_id": CHANNEL_ID,
        "message_id": MESSAGE_ID,
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_request_action_never_performs_the_action():
    service = make_discord_service(make_publisher())
    message = make_discord_message()

    await service.request_action(DiscordReplyAction(content="hi"), message)
    await service.request_action(DiscordKickAction(user_id=1), message)

    message.reply.assert_not_awaited()
    message.author.timeout.assert_not_awaited()
    message.guild.kick.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    ("configs", "expected"),
    [
        ({DiscordActionType.KICK: ActionSettings(requires_approval=True)}, True),
        ({DiscordActionType.KICK: ActionSettings(requires_approval=False)}, False),
        ({DiscordActionType.REPLY: ActionSettings(requires_approval=False)}, True),
    ],
)
async def test_request_action_flags_approval_from_action_settings(configs, expected):
    publisher = make_publisher()
    service = make_discord_service(publisher, action_configs=configs)

    await service.request_action(DiscordKickAction(user_id=1), make_discord_message())

    event = publisher.publish.await_args.args[0]
    assert event.requires_approval is expected
