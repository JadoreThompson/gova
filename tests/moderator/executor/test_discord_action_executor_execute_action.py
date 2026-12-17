from unittest.mock import AsyncMock

import pytest

from moderator.executor.schema import ActionResult

from .util import (
    FakeDiscord,
    make_executor,
    make_http_client,
    make_kick_action,
    make_reply_action,
    make_timeout_action,
)

RESULT = ActionResult(performed=True, success=True)


def _executor_with_handlers():
    executor = make_executor(FakeDiscord(), make_http_client({}))
    executor.execute_reply = AsyncMock(return_value=RESULT)
    executor.execute_kick = AsyncMock(return_value=RESULT)
    executor.execute_timeout = AsyncMock(return_value=RESULT)
    return executor


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    ("action_factory", "handler"),
    [
        (make_reply_action, "execute_reply"),
        (make_kick_action, "execute_kick"),
        (make_timeout_action, "execute_timeout"),
    ],
)
async def test_execute_action_dispatches_to_matching_handler(action_factory, handler):
    executor = _executor_with_handlers()
    action = action_factory()

    result = await executor.execute_action(action)

    assert result == RESULT
    getattr(executor, handler).assert_awaited_once_with(action)
    for other in {"execute_reply", "execute_kick", "execute_timeout"} - {handler}:
        getattr(executor, other).assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_action_rejects_unsupported_action_type():
    executor = _executor_with_handlers()
    action = make_kick_action()
    object.__setattr__(action, "type", "ban")

    with pytest.raises(ValueError, match="Unsupported action type"):
        await executor.execute_action(action)
