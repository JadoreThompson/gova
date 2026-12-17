import pytest

from .twitch_util import (
    BOT_ID,
    BROADCASTER_ID,
    MESSAGE_ID,
    make_executor,
    make_http,
    make_reply_action,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_reply_sends_threaded_chat_message():
    http = make_http()
    action = make_reply_action()

    result = await make_executor(http).execute_reply(action, BROADCASTER_ID, MESSAGE_ID)

    assert result.performed is True
    assert result.success is True
    http.post_chat_message.assert_awaited_once_with(
        broadcaster_id=BROADCASTER_ID,
        sender_id=BOT_ID,
        message=action.content,
        token_for=None,
        reply_to_message_id=MESSAGE_ID,
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_reply_does_not_check_for_existing_reply():
    http = make_http()

    await make_executor(http).execute_reply(make_reply_action(), BROADCASTER_ID, MESSAGE_ID)

    http.get_banned_users.assert_not_called()
    http.post_chat_message.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_reply_returns_failure_when_send_raises():
    http = make_http()
    http.post_chat_message.side_effect = RuntimeError("missing scope")

    result = await make_executor(http).execute_reply(make_reply_action(), BROADCASTER_ID, MESSAGE_ID)

    assert result.performed is True
    assert result.success is False
    assert result.error_msg == "missing scope"
