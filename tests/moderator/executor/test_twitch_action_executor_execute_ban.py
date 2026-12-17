from datetime import UTC, datetime, timedelta

import pytest

from .twitch_util import (
    BOT_ID,
    BROADCASTER_ID,
    USER_ID,
    banned_user,
    make_ban_action,
    make_executor,
    make_http,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_ban_bans_user_when_not_banned():
    http = make_http()
    action = make_ban_action()

    result = await make_executor(http).execute_ban(action, BROADCASTER_ID)

    assert result.performed is True
    assert result.success is True
    assert result.error_msg is None
    http.get_banned_users.assert_called_once_with(
        broadcaster_id=BROADCASTER_ID,
        token_for=None,
        user_ids=[USER_ID],
        max_results=1,
    )
    http.post_ban_user.assert_awaited_once_with(
        broadcaster_id=BROADCASTER_ID,
        moderator_id=BOT_ID,
        token_for=None,
        user_id=USER_ID,
        reason=action.reason,
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_ban_skips_when_user_already_permanently_banned():
    http = make_http(banned_user(expires_at=None))

    result = await make_executor(http).execute_ban(make_ban_action(), BROADCASTER_ID)

    assert result.performed is False
    assert result.success is True
    http.post_ban_user.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_ban_bans_user_who_is_only_timed_out():
    http = make_http(banned_user(datetime.now(UTC) + timedelta(minutes=5)))

    result = await make_executor(http).execute_ban(make_ban_action(), BROADCASTER_ID)

    assert result.performed is True
    assert result.success is True
    http.post_ban_user.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_ban_returns_failure_when_ban_raises():
    http = make_http()
    http.post_ban_user.side_effect = RuntimeError("missing scope")

    result = await make_executor(http).execute_ban(make_ban_action(), BROADCASTER_ID)

    assert result.performed is True
    assert result.success is False
    assert result.error_msg == "missing scope"


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_ban_returns_failure_when_precheck_raises():
    http = make_http()
    http.get_banned_users.side_effect = RuntimeError("unauthorized")

    result = await make_executor(http).execute_ban(make_ban_action(), BROADCASTER_ID)

    assert result.success is False
    assert result.error_msg == "unauthorized"
    http.post_ban_user.assert_not_awaited()
