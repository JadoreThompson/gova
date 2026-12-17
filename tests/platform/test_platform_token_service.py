from datetime import timedelta

import pytest
import sqlalchemy as sa

from auth.exception import DiscordAuthException
from auth.model import PlatformToken
from core.db.session import get_db_session
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform
from platform.exception import (
    PlatformNotConnectedException,
    PlatformReconnectRequiredException,
)
from platform.token import PlatformTokenService, RefreshedToken


async def _create_token(user_id, **overrides) -> PlatformToken:
    values = {
        "user_id": user_id,
        "platform": ModeratorPlatform.DISCORD,
        "token": "access-1",
        "refresh_token": "refresh-1",
        "scopes": ["identify", "guilds"],
        "expires_at": get_datetime() + timedelta(hours=1),
    }
    values.update(overrides)
    async with get_db_session() as db_sess:
        token = PlatformToken(**values)
        db_sess.add(token)
        await db_sess.flush()
        await db_sess.refresh(token)
        return token


@pytest.mark.asyncio(loop_scope="session")
async def test_get_token_returns_users_platform_token(create_user):
    user_id = create_user()
    created = await _create_token(user_id)
    service = PlatformTokenService()

    async with get_db_session() as db_sess:
        token = await service.get_token(
            user_id, ModeratorPlatform.DISCORD, db_sess
        )

    assert token.id == created.id
    assert token.token == "access-1"


@pytest.mark.asyncio(loop_scope="session")
async def test_get_token_raises_when_platform_not_connected(create_user):
    user_id = create_user()
    service = PlatformTokenService()

    with pytest.raises(PlatformNotConnectedException):
        async with get_db_session() as db_sess:
            await service.get_token(
                user_id, ModeratorPlatform.DISCORD, db_sess
            )


@pytest.mark.asyncio(loop_scope="session")
async def test_get_token_does_not_return_other_users_token(create_user):
    owner_id = create_user()
    other_id = create_user()
    await _create_token(owner_id)
    service = PlatformTokenService()

    with pytest.raises(PlatformNotConnectedException):
        async with get_db_session() as db_sess:
            await service.get_token(
                other_id, ModeratorPlatform.DISCORD, db_sess
            )


@pytest.mark.asyncio(loop_scope="session")
async def test_get_valid_token_skips_refresh_when_not_expiring(create_user):
    user_id = create_user()
    created = await _create_token(user_id)
    service = PlatformTokenService()

    async def refresh(_token):
        raise AssertionError("refresh should not be called")

    async with get_db_session() as db_sess:
        token = await service.get_valid_token(
            user_id,
            ModeratorPlatform.DISCORD,
            db_sess,
            refresh=refresh,
        )

    assert token.id == created.id
    assert token.token == "access-1"


@pytest.mark.asyncio(loop_scope="session")
async def test_get_valid_token_refreshes_expiring_token(create_user):
    user_id = create_user()
    created = await _create_token(
        user_id,
        expires_at=get_datetime() - timedelta(minutes=5),
    )
    service = PlatformTokenService()
    calls: list[PlatformToken] = []

    async def refresh(token):
        calls.append(token)
        return RefreshedToken(
            access_token="access-2",
            refresh_token="refresh-2",
            expires_in=3600,
            scopes=["identify", "guilds"],
        )

    async with get_db_session() as db_sess:
        token = await service.get_valid_token(
            user_id,
            ModeratorPlatform.DISCORD,
            db_sess,
            refresh=refresh,
        )
        await db_sess.commit()

    assert len(calls) == 1
    assert token.token == "access-2"
    assert token.refresh_token == "refresh-2"
    assert token.expires_at > get_datetime()

    async with get_db_session() as db_sess:
        stored = await db_sess.get(PlatformToken, created.id)

    assert stored.token == "access-2"
    assert stored.refresh_token == "refresh-2"
    assert stored.scopes == ["identify", "guilds"]
    assert stored.expires_at > get_datetime()


@pytest.mark.asyncio(loop_scope="session")
async def test_get_valid_token_keeps_refresh_token_when_omitted(create_user):
    user_id = create_user()
    await _create_token(
        user_id,
        expires_at=get_datetime() - timedelta(minutes=5),
    )
    service = PlatformTokenService()

    async def refresh(_token):
        return RefreshedToken(access_token="access-2", expires_in=3600)

    async with get_db_session() as db_sess:
        token = await service.get_valid_token(
            user_id,
            ModeratorPlatform.DISCORD,
            db_sess,
            refresh=refresh,
        )

    assert token.token == "access-2"
    assert token.refresh_token == "refresh-1"
    assert token.scopes == ["identify", "guilds"]


@pytest.mark.asyncio(loop_scope="session")
async def test_get_valid_token_raises_reconnect_required_when_refresh_fails(
    create_user,
):
    user_id = create_user()
    await _create_token(
        user_id,
        expires_at=get_datetime() - timedelta(minutes=5),
    )
    service = PlatformTokenService()

    async def refresh(_token):
        raise DiscordAuthException("refresh failed")

    with pytest.raises(PlatformReconnectRequiredException):
        async with get_db_session() as db_sess:
            await service.get_valid_token(
                user_id,
                ModeratorPlatform.DISCORD,
                db_sess,
                refresh=refresh,
            )


@pytest.mark.asyncio(loop_scope="session")
async def test_get_token_returns_latest_token_row(create_user):
    user_id = create_user()
    first = await _create_token(user_id, token="old-access")
    latest = await _create_token(user_id, token="new-access")
    service = PlatformTokenService()

    async with get_db_session() as db_sess:
        token = await service.get_token(
            user_id, ModeratorPlatform.DISCORD, db_sess
        )

    assert token.id == latest.id
    assert token.id != first.id
    assert token.token == "new-access"
