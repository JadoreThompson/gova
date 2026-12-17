from unittest.mock import AsyncMock, patch

import pytest

from moderator.action.twitch import TwitchTimeoutAction
from moderator.agent.twitch import TwitchEvaluationAgentOutput
from moderator.event import TwitchActionRequestedEvent

from .util import CHATTER_ID, make_publisher, make_twitch_message, make_twitch_service


@pytest.mark.asyncio(loop_scope="session")
async def test_process_message_requests_the_evaluated_action():
    publisher = make_publisher()
    service = make_twitch_service(publisher)
    action = TwitchTimeoutAction(user_id=CHATTER_ID, duration=60)

    with (
        patch("moderator.service.twitch.MinifiedTwitchMessage.from_twitch_message"),
        patch(
            "moderator.service.twitch.evaluate_twitch_message",
            AsyncMock(
                return_value=TwitchEvaluationAgentOutput(
                    score=0.9, reason="test", action=action
                )
            ),
        ),
    ):
        await service.process_message(make_twitch_message())

    event = publisher.publish.await_args.args[0]
    assert isinstance(event, TwitchActionRequestedEvent)
    assert event.action == action


@pytest.mark.asyncio(loop_scope="session")
async def test_process_message_ignores_the_bots_own_messages():
    publisher = make_publisher()
    service = make_twitch_service(publisher, bot_id=CHATTER_ID)
    evaluate = AsyncMock()

    with patch("moderator.service.twitch.evaluate_twitch_message", evaluate):
        await service.process_message(make_twitch_message())

    evaluate.assert_not_awaited()
    publisher.publish.assert_not_awaited()
