import pytest

from .util import (
    BOT_ID,
    GUILD_ID,
    USER_ID,
    FakeDiscord,
    make_executor,
    make_http_client,
    make_kick_action,
)


def _audit_log(*target_ids: int) -> dict:
    return {
        "audit_log_entries": [{"target_id": str(target)} for target in target_ids]
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_kick_kicks_member_when_no_prior_kick():
    discord_fake = FakeDiscord()
    http = make_http_client(_audit_log())
    executor = make_executor(discord_fake, http)

    result = await executor.execute_kick(make_kick_action(), GUILD_ID)

    assert result.performed is True
    assert result.success is True
    assert result.error_msg is None
    http.get.assert_awaited_once_with(
        f"guilds/{GUILD_ID}/audit-logs",
        params={"action_type": 20, "user_id": BOT_ID},
    )
    discord_fake.guild.get_member.assert_called_once_with(USER_ID)
    discord_fake.member.kick.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_kick_ignores_kicks_of_other_members():
    discord_fake = FakeDiscord()
    executor = make_executor(discord_fake, make_http_client(_audit_log(USER_ID + 1)))

    result = await executor.execute_kick(make_kick_action(), GUILD_ID)

    assert result.performed is True
    discord_fake.member.kick.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_kick_fetches_guild_and_member_when_not_cached():
    discord_fake = FakeDiscord(cached=False)
    executor = make_executor(discord_fake, make_http_client(_audit_log()))

    result = await executor.execute_kick(make_kick_action(), GUILD_ID)

    assert result.success is True
    discord_fake.client.fetch_guild.assert_awaited_once_with(GUILD_ID)
    discord_fake.guild.fetch_member.assert_awaited_once_with(USER_ID)
    discord_fake.member.kick.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_kick_skips_when_member_already_kicked():
    discord_fake = FakeDiscord()
    executor = make_executor(discord_fake, make_http_client(_audit_log(USER_ID)))

    result = await executor.execute_kick(make_kick_action(), GUILD_ID)

    assert result.performed is False
    assert result.success is True
    discord_fake.member.kick.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_kick_returns_failure_when_kick_raises():
    discord_fake = FakeDiscord()
    discord_fake.member.kick.side_effect = RuntimeError("missing permissions")
    executor = make_executor(discord_fake, make_http_client(_audit_log()))

    result = await executor.execute_kick(make_kick_action(), GUILD_ID)

    assert result.performed is True
    assert result.success is False
    assert result.error_msg == "missing permissions"


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_kick_returns_failure_when_audit_lookup_fails():
    discord_fake = FakeDiscord()
    http = make_http_client({})
    http.get.side_effect = RuntimeError("connection reset")
    executor = make_executor(discord_fake, http)

    result = await executor.execute_kick(make_kick_action(), GUILD_ID)

    assert result.success is False
    assert result.error_msg == "connection reset"
    discord_fake.member.kick.assert_not_awaited()
