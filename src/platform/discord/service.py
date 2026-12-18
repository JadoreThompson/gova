from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from auth.exception import DiscordAuthException, DiscordMissingScopesException
from auth.model import PlatformToken
from auth.service.discord.auth import DiscordAuthService
from moderator.enums import ModeratorPlatform
from platform.discord.schema import DiscordGuildResponse, DiscordMeResponse
from platform.token import PlatformTokenService, RefreshedToken

DISCORD_CDN_BASE_URL = "https://cdn.discordapp.com"


def _asset_url(path: str, asset_id: str, asset_hash: str | None) -> str | None:
    if not asset_hash:
        return None
    extension = "gif" if asset_hash.startswith("a_") else "png"
    return f"{DISCORD_CDN_BASE_URL}/{path}/{asset_id}/{asset_hash}.{extension}?size=128"


class DiscordConnectionService:
    def __init__(
        self,
        auth_service: DiscordAuthService,
        token_service: PlatformTokenService,
    ) -> None:
        self._auth_service = auth_service
        self._token_service = token_service

    async def _refresh_token(self, token: PlatformToken) -> RefreshedToken:
        if not token.refresh_token:
            raise DiscordAuthException("Missing Discord refresh token")
        refreshed = await self._auth_service.refresh_token(token.refresh_token)
        scopes = DiscordAuthService.parse_scopes(refreshed.scope)
        return RefreshedToken(
            access_token=refreshed.access_token,
            refresh_token=refreshed.refresh_token,
            expires_in=refreshed.expires_in,
            scopes=scopes or None,
        )

    @staticmethod
    def _require_scope(token: PlatformToken, scope: str) -> None:
        if scope not in (token.scopes or []):
            raise DiscordMissingScopesException([scope])

    async def _get_valid_token(
        self,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        scope: str,
    ) -> PlatformToken:
        token = await self._token_service.get_valid_token(
            user_id,
            ModeratorPlatform.DISCORD,
            db_sess,
            refresh=self._refresh_token,
        )
        self._require_scope(token, scope)
        return token

    async def get_me(
        self,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> DiscordMeResponse:
        token = await self._get_valid_token(
            user_id, db_sess, scope="identify"
        )
        profile = await self._auth_service.fetch_profile(token.token)
        if (
            token.platform_user_id != profile.id
            or token.platform_login != profile.username
        ):
            token.platform_user_id = profile.id
            token.platform_login = profile.username
            await db_sess.flush()
        return DiscordMeResponse.from_profile(
            profile,
            avatar_url=_asset_url("avatars", profile.id, profile.avatar),
        )

    async def get_guilds(
        self,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        search: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[DiscordGuildResponse], bool]:
        token = await self._get_valid_token(user_id, db_sess, scope="guilds")
        raw_guilds = await self._auth_service.fetch_guilds(token.token)
        guilds = [
            DiscordGuildResponse(
                id=str(raw_guild["id"]),
                name=str(raw_guild["name"]),
                icon=_asset_url(
                    "icons",
                    str(raw_guild["id"]),
                    raw_guild.get("icon"),
                ),
                owner=True,
            )
            for raw_guild in raw_guilds
            if raw_guild.get("owner") is True
        ]

        if search is not None:
            needle = search.strip().casefold()
            if needle:
                guilds = [
                    guild for guild in guilds if needle in guild.name.casefold()
                ]

        start = (page - 1) * limit
        end = start + limit
        return guilds[start:end], len(guilds) > end
