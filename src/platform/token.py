from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from auth.exception import DiscordAuthException, TwitchAuthException
from auth.model import PlatformToken
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform
from platform.exception import (
    PlatformNotConnectedException,
    PlatformReconnectRequiredException,
)


@dataclass(frozen=True)
class RefreshedToken:
    access_token: str
    expires_in: int
    refresh_token: str | None = None
    scopes: list[str] | None = None


RefreshCallback = Callable[[PlatformToken], Awaitable[RefreshedToken]]


class PlatformTokenService:
    def __init__(self, *, refresh_skew_secs: int = 60) -> None:
        self._refresh_skew_secs = refresh_skew_secs

    async def get_token(
        self,
        user_id: uuid.UUID,
        platform: ModeratorPlatform,
        db_sess: AsyncSession,
    ) -> PlatformToken:
        token = await db_sess.scalar(
            sa.select(PlatformToken)
            .where(
                PlatformToken.user_id == user_id,
                PlatformToken.platform == platform,
            )
            .order_by(PlatformToken.created_at.desc())
            .limit(1)
        )
        if token is None:
            raise PlatformNotConnectedException(platform)
        return token

    async def get_valid_token(
        self,
        user_id: uuid.UUID,
        platform: ModeratorPlatform,
        db_sess: AsyncSession,
        *,
        refresh: RefreshCallback,
    ) -> PlatformToken:
        token = await self.get_token(user_id, platform, db_sess)
        if not self._needs_refresh(token):
            return token

        try:
            refreshed = await refresh(token)
        except (DiscordAuthException, TwitchAuthException) as exc:
            raise PlatformReconnectRequiredException(platform) from exc

        token.token = refreshed.access_token
        if refreshed.refresh_token:
            token.refresh_token = refreshed.refresh_token
        if refreshed.scopes is not None:
            token.scopes = refreshed.scopes
        token.expires_at = get_datetime() + timedelta(
            seconds=refreshed.expires_in
        )
        await db_sess.flush()
        return token

    def _needs_refresh(self, token: PlatformToken) -> bool:
        if token.expires_at is None:
            return False
        return token.expires_at <= get_datetime() + timedelta(
            seconds=self._refresh_skew_secs
        )
