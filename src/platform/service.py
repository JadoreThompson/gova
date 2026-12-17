from __future__ import annotations

import logging
import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from auth.exception import DiscordAuthException, TwitchAuthException
from auth.model import PlatformToken
from moderator.enums import ModeratorPlatform
from platform.discord.service import DiscordConnectionService
from platform.exception import (
    PlatformNotConnectedException,
    PlatformReconnectRequiredException,
)
from platform.schema import UserConnectionResponse
from platform.twitch.service import TwitchConnectionService

_LOGGED_CONNECTION_ERRORS = (
    PlatformNotConnectedException,
    PlatformReconnectRequiredException,
    DiscordAuthException,
    TwitchAuthException,
)


class PlatformConnectionService:
    def __init__(
        self,
        discord_service: DiscordConnectionService,
        twitch_service: TwitchConnectionService,
    ) -> None:
        self._discord_service = discord_service
        self._twitch_service = twitch_service
        self._logger = logging.getLogger(self.__class__.__name__)

    async def list_connections(
        self,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> list[UserConnectionResponse]:
        tokens = (
            await db_sess.scalars(
                sa.select(PlatformToken)
                .where(PlatformToken.user_id == user_id)
                .order_by(PlatformToken.created_at.asc())
            )
        ).all()

        connections: list[UserConnectionResponse] = []
        for token in tokens:
            connection = await self._get_connection(user_id, token.platform, db_sess)
            if connection is not None:
                connections.append(connection)
        return connections

    async def _get_connection(
        self,
        user_id: uuid.UUID,
        platform: ModeratorPlatform,
        db_sess: AsyncSession,
    ) -> UserConnectionResponse | None:
        try:
            if platform == ModeratorPlatform.DISCORD:
                profile = await self._discord_service.get_me(user_id, db_sess)
                return UserConnectionResponse(
                    platform=ModeratorPlatform.DISCORD,
                    platform_user_id=profile.id,
                    avatar=profile.avatar,
                    username=profile.username,
                )
            if platform == ModeratorPlatform.TWITCH:
                profile = await self._twitch_service.get_profile(
                    user_id, db_sess
                )
                return UserConnectionResponse(
                    platform=ModeratorPlatform.TWITCH,
                    platform_user_id=profile.id,
                    avatar=profile.profile_image_url,
                    username=profile.login,
                )
        except _LOGGED_CONNECTION_ERRORS as exc:
            self._logger.warning(
                "Skipping %s connection for user %s: %s",
                platform,
                user_id,
                exc,
            )
        return None
