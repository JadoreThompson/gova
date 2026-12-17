from datetime import timedelta

import pytest

from .util import (
    BOT_ID,
    GUILD_ID,
    USER_ID,
    FakeDiscord,
    make_executor,
    make_http_client,
    make_timeout_action,
    timeout_until,
)


def _audit_log(*entries: dict) -> dict:
    return {"audit_log_entries": list(entries)}


def _entry(target_id: int = USER_ID, reason=None, until=None) -> dict:
    entry = {"target_id": str(target_id)}
    if reason is not None:
        entry["reason"] = reason
    if until is not None:
        entry["changes"] = [
            {"key": "communication_disabled_until", "new_value": until.isoformat()}
        ]
    return entry


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_times_out_member_when_no_prior_timeout():
    discord_fake = FakeDiscord()
    http = make_http_client(_audit_log())
    executor = make_executor(discord_fake, http)
    action = make_timeout_action()

    result = await executor.execute_timeout(action, GUILD_ID)

    assert result.performed is True
    assert result.success is True
    assert result.error_msg is None
    http.get.assert_awaited_once_with(
        f"guilds/{GUILD_ID}/audit-logs",
        params={"action_type": 24, "user_id": BOT_ID},
    )
    discord_fake.guild.get_member.assert_called_once_with(USER_ID)
    discord_fake.member.timeout.assert_awaited_once_with(
        timeout_until(action), reason=str(action.id)
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_fetches_guild_and_member_when_not_cached():
    discord_fake = FakeDiscord(cached=False)
    executor = make_executor(discord_fake, make_http_client(_audit_log()))

    result = await executor.execute_timeout(make_timeout_action(), GUILD_ID)

    assert result.success is True
    discord_fake.client.fetch_guild.assert_awaited_once_with(GUILD_ID)
    discord_fake.guild.fetch_member.assert_awaited_once_with(USER_ID)
    discord_fake.member.timeout.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_skips_when_audit_reason_matches_action_id():
    discord_fake = FakeDiscord()
    action = make_timeout_action()
    executor = make_executor(
        discord_fake, make_http_client(_audit_log(_entry(reason=str(action.id))))
    )

    result = await executor.execute_timeout(action, GUILD_ID)

    assert result.performed is False
    assert result.success is True
    discord_fake.member.timeout.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_skips_when_audit_until_matches():
    discord_fake = FakeDiscord()
    action = make_timeout_action()
    executor = make_executor(
        discord_fake,
        make_http_client(_audit_log(_entry(until=timeout_until(action)))),
    )

    result = await executor.execute_timeout(action, GUILD_ID)

    assert result.performed is False
    assert result.success is True
    discord_fake.member.timeout.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    "entry_factory",
    [
        # Same reason/until but for a different member.
        lambda action: _entry(
            target_id=USER_ID + 1, reason=str(action.id), until=timeout_until(action)
        ),
        # Same member, different action and a different timeout end.
        lambda action: _entry(
            reason="some-other-action",
            until=timeout_until(action) + timedelta(seconds=1),
        ),
    ],
    ids=["other-member", "different-timeout"],
)
async def test_execute_timeout_ignores_unrelated_audit_entries(entry_factory):
    discord_fake = FakeDiscord()
    action = make_timeout_action()
    executor = make_executor(
        discord_fake, make_http_client(_audit_log(entry_factory(action)))
    )

    result = await executor.execute_timeout(action, GUILD_ID)

    assert result.performed is True
    discord_fake.member.timeout.assert_awaited_once()


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_returns_failure_when_timeout_raises():
    discord_fake = FakeDiscord()
    discord_fake.member.timeout.side_effect = RuntimeError("missing permissions")
    executor = make_executor(discord_fake, make_http_client(_audit_log()))

    result = await executor.execute_timeout(make_timeout_action(), GUILD_ID)

    assert result.performed is True
    assert result.success is False
    assert result.error_msg == "missing permissions"


@pytest.mark.asyncio(loop_scope="session")
async def test_execute_timeout_returns_failure_when_audit_lookup_fails():
    discord_fake = FakeDiscord()
    http = make_http_client({})
    http.get.side_effect = RuntimeError("connection reset")
    executor = make_executor(discord_fake, http)

    result = await executor.execute_timeout(make_timeout_action(), GUILD_ID)

    assert result.success is False
    assert result.error_msg == "connection reset"
    discord_fake.member.timeout.assert_not_awaited()
