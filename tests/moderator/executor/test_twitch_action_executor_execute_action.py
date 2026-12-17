from unittest.mock import AsyncMock

import pytest

from moderator.executor.schema import ActionResult

from .twitch_util import (
    make_ban_action,
    make_executor,
    make_http,
    make_reply_action,
    make_timeout_action,
)

RESULT = ActionResult(performed=True, success=True)
HANDLERS = {"execute_reply", "execute_timeout", "execute_ban"}


def _executor_with_handlers():
    executor = make_executor(make_http())
    for handler in HANDLERS:
        setattr(executor, handler, AsyncMock(return_value=RESULT))
    return executor


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    ("action_factory", "handler"),
    [
        (make_reply_action, "execute_reply"),
        (make_timeout_action, "execute_timeout"),
        (make_ban_action, "execute_ban"),
    ],
)
async def test_execute_action_dispatches_to_matching_handler(action_factory, handler):
    executor = _executor_with_handlers()
    action = action_factory()

    result = await executor.execute_action(action)

    assert result == RESULT
    getattr(executor, handler).assert_awaited_once_with(action)
    for other in HANDLERS - {handler}:
        getattr(executor, other).assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_action_rejects_unsupported_action_type():
    executor = _executor_with_handlers()
    action = make_ban_action()
    object.__setattr__(action, "type", "kick")

    with pytest.raises(ValueError, match="Unsupported action type"):
        await executor.execute_action(action)
