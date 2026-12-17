import pytest

from .util import (
    BOT_ID,
    CHANNEL_ID,
    GUILD_ID,
    MESSAGE_ID,
    FakeDiscord,
    make_executor,
    make_http_client,
    make_reply_action,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_reply_posts_reply_when_none_exists():
    discord_fake = FakeDiscord()
    http = make_http_client({"messages": []})
    executor = make_executor(discord_fake, http)
    action = make_reply_action()

    result = await executor.execute_reply(action, GUILD_ID, CHANNEL_ID, MESSAGE_ID)

    assert result.performed is True
    assert result.success is True
    http.get.assert_awaited_once_with(
        f"guilds/{GUILD_ID}/messages/search",
        params={
            "channel_id": CHANNEL_ID,
            "author_id": BOT_ID,
            "replied_to_message_id": MESSAGE_ID,
            "limit": 1,
        },
    )
    discord_fake.client.get_guild.assert_called_once_with(GUILD_ID)
    discord_fake.guild.get_channel.assert_called_once_with(CHANNEL_ID)
    discord_fake.channel.fetch_message.assert_awaited_once_with(MESSAGE_ID)
    discord_fake.message.reply.assert_awaited_once_with(action.content)


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_reply_fetches_guild_and_channel_when_not_cached():
    discord_fake = FakeDiscord(cached=False)
    executor = make_executor(discord_fake, make_http_client({"messages": []}))

    result = await executor.execute_reply(make_reply_action(), GUILD_ID, CHANNEL_ID, MESSAGE_ID)

    assert result.performed is True
    assert result.success is True
    discord_fake.client.fetch_guild.assert_awaited_once_with(GUILD_ID)
    discord_fake.guild.fetch_channel.assert_awaited_once_with(CHANNEL_ID)
    discord_fake.message.reply.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_reply_skips_when_reply_already_exists():
    discord_fake = FakeDiscord()
    executor = make_executor(
        discord_fake, make_http_client({"messages": [[{"id": "1"}]]})
    )

    result = await executor.execute_reply(make_reply_action(), GUILD_ID, CHANNEL_ID, MESSAGE_ID)

    assert result.performed is False
    assert result.success is True
    discord_fake.message.reply.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_reply_returns_failure_when_reply_raises():
    discord_fake = FakeDiscord()
    discord_fake.message.reply.side_effect = RuntimeError("missing permissions")
    executor = make_executor(discord_fake, make_http_client({"messages": []}))

    result = await executor.execute_reply(make_reply_action(), GUILD_ID, CHANNEL_ID, MESSAGE_ID)

    assert result.performed is True
    assert result.success is False


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_reply_returns_failure_when_search_fails():
    discord_fake = FakeDiscord()
    http = make_http_client({})
    http.get.side_effect = RuntimeError("connection reset")
    executor = make_executor(discord_fake, http)

    result = await executor.execute_reply(make_reply_action(), GUILD_ID, CHANNEL_ID, MESSAGE_ID)

    assert result.performed is True
    assert result.success is False
    discord_fake.message.reply.assert_not_awaited()
