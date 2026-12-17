from unittest.mock import AsyncMock, patch

import pytest

from moderator.action.discord import DiscordTimeoutAction
from moderator.agent.discord import EvaluationAgentOutput
from moderator.event import DiscordActionRequestedEvent

from .util import AUTHOR_ID, make_discord_message, make_discord_service, make_publisher


def _evaluation(action):
    return EvaluationAgentOutput(
        score=0.9 if action else 0.0, reason="test", action=action
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_process_message_requests_the_evaluated_action_without_executing():
    publisher = make_publisher()
    service = make_discord_service(publisher)
    message = make_discord_message()
    action = DiscordTimeoutAction(user_id=AUTHOR_ID, duration=600)

    with (
        patch.object(service, "_get_message_conversation", AsyncMock(return_value=[])),
        patch(
            "moderator.service.discord.MinifiedDiscordMessage.from_discord_message"
        ),
        patch(
            "moderator.service.discord.evaluate_discord_message",
            AsyncMock(return_value=_evaluation(action)),
        ),
    ):
        await service.process_message(message)

    event = publisher.publish.await_args.args[0]
    assert isinstance(event, DiscordActionRequestedEvent)
    assert event.action == action
    message.author.timeout.assert_not_awaited()
    message.reply.assert_not_awaited()
    message.guild.kick.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_process_message_publishes_nothing_without_an_action():
    publisher = make_publisher()
    service = make_discord_service(publisher)

    with (
        patch.object(service, "_get_message_conversation", AsyncMock(return_value=[])),
        patch(
            "moderator.service.discord.MinifiedDiscordMessage.from_discord_message"
        ),
        patch(
            "moderator.service.discord.evaluate_discord_message",
            AsyncMock(return_value=_evaluation(None)),
        ),
    ):
        await service.process_message(make_discord_message())

    publisher.publish.assert_not_awaited()
