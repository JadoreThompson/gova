import inspect
from unittest.mock import AsyncMock

import pytest

from moderator.executor.schema import ActionResult
from moderator.executor.twitch import TwitchActionExecutor

from .twitch_util import (
    BROADCASTER_ID,
    CONTEXT,
    MESSAGE_ID,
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
    ("action_factory", "handler", "context_args"),
    [
        (make_reply_action, "execute_reply", (BROADCASTER_ID, MESSAGE_ID)),
        (make_timeout_action, "execute_timeout", (BROADCASTER_ID,)),
        (make_ban_action, "execute_ban", (BROADCASTER_ID,)),
    ],
)
async def test_execute_action_dispatches_context_to_matching_handler(
    action_factory, handler, context_args
):
    executor = _executor_with_handlers()
    action = action_factory()

    result = await executor.execute_action(action, **CONTEXT)

    assert result == RESULT
    getattr(executor, handler).assert_awaited_once_with(action, *context_args)
    for other in HANDLERS - {handler}:
        getattr(executor, other).assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_action_requires_execution_context():
    executor = _executor_with_handlers()

    with pytest.raises(TypeError):
        await executor.execute_action(make_ban_action())


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_action_rejects_unsupported_action_type():
    executor = _executor_with_handlers()
    action = make_ban_action()
    object.__setattr__(action, "type", "kick")

    with pytest.raises(ValueError, match="Unsupported action type"):
        await executor.execute_action(action, **CONTEXT)


def test_twitch_execute_action_takes_context_as_keyword_arguments():
    params = inspect.signature(TwitchActionExecutor.execute_action).parameters

    assert list(params)[:3] == ["self", "action", "args"]
    assert params["args"].kind is inspect.Parameter.VAR_POSITIONAL
    assert params["kwargs"].kind is inspect.Parameter.VAR_KEYWORD
    for name in ("broadcaster_id", "message_id"):
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY
