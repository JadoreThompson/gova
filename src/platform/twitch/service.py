from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from auth.exception import TwitchAuthException
from auth.model import PlatformToken
from auth.schema import TwitchUserResponse
from auth.service.twitch.auth import TwitchAuthService
from moderator.enums import ModeratorPlatform
from platform.token import PlatformTokenService, RefreshedToken
from platform.twitch.schema import TwitchMeResponse


class TwitchConnectionService:
    def __init__(
        self,
        auth_service: TwitchAuthService,
        token_service: PlatformTokenService,
    ) -> None:
        self._auth_service = auth_service
        self._token_service = token_service

    async def _refresh_token(self, token: PlatformToken) -> RefreshedToken:
        if not token.refresh_token:
            raise TwitchAuthException("Missing Twitch refresh token")
        refreshed = await self._auth_service.refresh_token(token.refresh_token)
        scopes = (
            [scope for scope in refreshed.scope.split(" ") if scope]
            if isinstance(refreshed.scope, str)
            else list(refreshed.scope)
        )
        return RefreshedToken(
            access_token=refreshed.access_token,
            refresh_token=refreshed.refresh_token,
            expires_in=refreshed.expires_in,
            scopes=scopes or None,
        )

    async def get_profile(
        self,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> TwitchUserResponse:
        token = await self._token_service.get_valid_token(
            user_id,
            ModeratorPlatform.TWITCH,
            db_sess,
            refresh=self._refresh_token,
        )
        profile = await self._auth_service.fetch_profile(token.token)
        if (
            token.platform_user_id != profile.id
            or token.platform_login != profile.login
        ):
            token.platform_user_id = profile.id
            token.platform_login = profile.login
            await db_sess.flush()
        return profile

    async def get_me(
        self,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> TwitchMeResponse:
        profile = await self.get_profile(user_id, db_sess)
        return TwitchMeResponse.from_profile(profile)
