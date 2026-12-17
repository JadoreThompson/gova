from datetime import UTC, datetime, timedelta

import pytest

from moderator.executor.twitch import TWITCH_TIMEOUT_MAX_SECONDS

from .twitch_util import (
    BOT_ID,
    BROADCASTER_ID,
    USER_ID,
    banned_user,
    make_executor,
    make_http,
    make_timeout_action,
    timeout_until,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_times_out_user_when_not_banned():
    http = make_http()
    action = make_timeout_action()

    result = await make_executor(http).execute_timeout(action, BROADCASTER_ID)

    assert result.performed is True
    assert result.success is True
    assert result.error_msg is None
    http.get_banned_users.assert_called_once_with(
        broadcaster_id=BROADCASTER_ID,
        token_for=None,
        user_ids=[USER_ID],
        max_results=1,
    )
    http.post_ban_user.assert_awaited_once()
    kwargs = http.post_ban_user.await_args.kwargs
    assert kwargs["broadcaster_id"] == BROADCASTER_ID
    assert kwargs["moderator_id"] == BOT_ID
    assert kwargs["token_for"] is None
    assert kwargs["user_id"] == USER_ID
    assert kwargs["reason"] == action.reason
    # Duration is the time remaining until timestamp + duration.
    assert action.duration - 5 <= kwargs["duration"] <= action.duration


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_uses_remaining_duration_on_retry():
    http = make_http()
    issued = int(datetime.now(UTC).timestamp()) - 200
    action = make_timeout_action(timestamp=issued, duration=600)

    await make_executor(http).execute_timeout(action, BROADCASTER_ID)

    duration = http.post_ban_user.await_args.kwargs["duration"]
    assert 395 <= duration <= 400


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_caps_duration_at_twitch_maximum():
    http = make_http()
    action = make_timeout_action(duration=TWITCH_TIMEOUT_MAX_SECONDS * 2)

    await make_executor(http).execute_timeout(action, BROADCASTER_ID)

    assert (
        http.post_ban_user.await_args.kwargs["duration"] == TWITCH_TIMEOUT_MAX_SECONDS
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_skips_when_timeout_window_has_passed():
    http = make_http()
    issued = int(datetime.now(UTC).timestamp()) - 1000
    action = make_timeout_action(timestamp=issued, duration=600)

    result = await make_executor(http).execute_timeout(action, BROADCASTER_ID)

    assert result.performed is False
    assert result.success is True
    http.post_ban_user.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    "expires_at",
    [
        lambda action: None,  # permanently banned
        lambda action: timeout_until(action),
        lambda action: timeout_until(action) + timedelta(minutes=5),
    ],
    ids=["permanent-ban", "same-end", "later-end"],
)
async def test_execute_timeout_skips_when_already_in_effect(expires_at):
    action = make_timeout_action()
    http = make_http(banned_user(expires_at(action)))

    result = await make_executor(http).execute_timeout(action, BROADCASTER_ID)

    assert result.performed is False
    assert result.success is True
    http.post_ban_user.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_extends_shorter_existing_timeout():
    action = make_timeout_action()
    http = make_http(banned_user(timeout_until(action) - timedelta(minutes=5)))

    result = await make_executor(http).execute_timeout(action, BROADCASTER_ID)

    assert result.performed is True
    assert result.success is True
    http.post_ban_user.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_returns_failure_when_timeout_raises():
    http = make_http()
    http.post_ban_user.side_effect = RuntimeError("missing scope")

    result = await make_executor(http).execute_timeout(make_timeout_action(), BROADCASTER_ID)

    assert result.performed is True
    assert result.success is False
    assert result.error_msg == "missing scope"


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_returns_failure_when_precheck_raises():
    http = make_http()
    http.get_banned_users.side_effect = RuntimeError("unauthorized")

    result = await make_executor(http).execute_timeout(make_timeout_action(), BROADCASTER_ID)

    assert result.success is False
    assert result.error_msg == "unauthorized"
    http.post_ban_user.assert_not_awaited()
