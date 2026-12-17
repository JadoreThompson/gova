import inspect
from unittest.mock import AsyncMock

import pytest

from moderator.executor.base import PlatformActionExecutor
from moderator.executor.discord import DiscordActionExecutor
from moderator.executor.schema import ActionResult

from .util import (
    CHANNEL_ID,
    CONTEXT,
    GUILD_ID,
    MESSAGE_ID,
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
    ("action_factory", "handler", "context_args"),
    [
        (make_reply_action, "execute_reply", (GUILD_ID, CHANNEL_ID, MESSAGE_ID)),
        (make_kick_action, "execute_kick", (GUILD_ID,)),
        (make_timeout_action, "execute_timeout", (GUILD_ID,)),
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
    for other in {"execute_reply", "execute_kick", "execute_timeout"} - {handler}:
        getattr(executor, other).assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_action_ignores_unrelated_context_kwargs():
    executor = _executor_with_handlers()
    action = make_kick_action()

    result = await executor.execute_action(action, **CONTEXT, broadcaster_id="x")

    assert result == RESULT
    executor.execute_kick.assert_awaited_once_with(action, GUILD_ID)


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_action_requires_execution_context():
    executor = _executor_with_handlers()

    with pytest.raises(TypeError):
        await executor.execute_action(make_kick_action())


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_action_rejects_unsupported_action_type():
    executor = _executor_with_handlers()
    action = make_kick_action()
    object.__setattr__(action, "type", "ban")

    with pytest.raises(ValueError, match="Unsupported action type"):
        await executor.execute_action(action, **CONTEXT)


def test_base_execute_action_signature_accepts_action_args_and_kwargs():
    params = list(
        inspect.signature(PlatformActionExecutor.execute_action).parameters.values()
    )

    assert [p.name for p in params] == ["self", "action", "args", "kwargs"]
    assert params[2].kind is inspect.Parameter.VAR_POSITIONAL
    assert params[3].kind is inspect.Parameter.VAR_KEYWORD


def test_discord_execute_action_takes_context_as_keyword_arguments():
    params = inspect.signature(DiscordActionExecutor.execute_action).parameters

    assert list(params)[:3] == ["self", "action", "args"]
    assert params["args"].kind is inspect.Parameter.VAR_POSITIONAL
    assert params["kwargs"].kind is inspect.Parameter.VAR_KEYWORD
    for name in ("guild_id", "channel_id", "message_id"):
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY
