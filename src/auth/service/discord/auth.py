import json
import logging
import uuid
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlencode

import aiohttp
import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from auth.exception import DiscordAuthException, DiscordMissingScopesException
from auth.model import DiscordBotAuthorization, PlatformToken
from auth.schema import (
    DiscordBotAuthorizationResponse,
    DiscordTokenResponse,
    DiscordUserResponse,
    PlatformTokenResponse,
)
from config import (
    DISCORD_BOT_REDIRECT_URI,
    DISCORD_CLIENT_ID,
    DISCORD_CLIENT_SECRET,
    DISCORD_REDIRECT_URI,
)
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform
from user.exception import UserNotFoundException
from user.model import User

DISCORD_AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
DISCORD_API_BASE_URL = "https://discord.com/api"
DISCORD_TOKEN_URL = f"{DISCORD_API_BASE_URL}/oauth2/token"
DISCORD_USERS_ME_URL = f"{DISCORD_API_BASE_URL}/users/@me"
DISCORD_USERS_ME_GUILDS_URL = f"{DISCORD_API_BASE_URL}/users/@me/guilds"

DISCORD_OAUTH_SCOPES = ("identify", "guilds")
DISCORD_USER_OAUTH_SCOPES = DISCORD_OAUTH_SCOPES
DISCORD_BOT_OAUTH_SCOPES = ("bot",)


class DiscordAuthService:
    def __init__(
        self,
        *,
        client_id: str = DISCORD_CLIENT_ID,
        client_secret: str = DISCORD_CLIENT_SECRET,
        redirect_uri: str = DISCORD_REDIRECT_URI,
        bot_redirect_uri: str = DISCORD_BOT_REDIRECT_URI,
        token_url: str = DISCORD_TOKEN_URL,
        authorize_url: str = DISCORD_AUTHORIZE_URL,
        users_me_url: str = DISCORD_USERS_ME_URL,
        users_me_guilds_url: str = DISCORD_USERS_ME_GUILDS_URL,
        scopes: Iterable[str] = DISCORD_OAUTH_SCOPES,
        bot_scopes: Iterable[str] = DISCORD_BOT_OAUTH_SCOPES,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._bot_redirect_uri = bot_redirect_uri
        self._token_url = token_url
        self._authorize_url = authorize_url
        self._users_me_url = users_me_url
        self._users_me_guilds_url = users_me_guilds_url
        self._scopes = tuple(scopes)
        self._bot_scopes = tuple(bot_scopes)
        self._session = session
        self._logger = logging.getLogger(self.__class__.__name__)

    @asynccontextmanager
    async def _client(self) -> AsyncIterator[aiohttp.ClientSession]:
        if self._session is not None:
            yield self._session
            return
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            yield session

    def build_authorize_url(
        self,
        *,
        state: str | None = None,
        bot: bool = False,
        permissions: str | int | None = None,
        response_type: str = "code",
    ) -> str:
        redirect_uri = self._bot_redirect_uri if bot else self._redirect_uri
        scopes = self._bot_scopes if bot else self._scopes
        params = {
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "response_type": response_type,
            "scope": " ".join(scopes),
        }
        if permissions is not None:
            params["permissions"] = str(permissions)
        if state:
            params["state"] = state
        return f"{self._authorize_url}?{urlencode(params)}"

    def generate_oauth_url(
        self, *, state: str | None = None, force_verify: bool = False
    ) -> str:
        url = self.build_authorize_url(state=state)
        if force_verify:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}prompt=consent"
        return url

    def generate_bot_oauth_url(
        self,
        *,
        state: str | None = None,
        force_verify: bool = False,
        permissions: str | int | None = None,
    ) -> str:
        url = self.build_authorize_url(
            state=state,
            bot=True,
            permissions=permissions,
        )
        if force_verify:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}prompt=consent"
        return url

    @staticmethod
    def parse_scopes(scope: str | list[str] | None) -> list[str]:
        if scope is None:
            return []
        if isinstance(scope, str):
            return [item for item in scope.split() if item]
        return [str(item) for item in scope if item]

    @staticmethod
    def _require_scopes(
        granted: Iterable[str], required: Iterable[str]
    ) -> None:
        granted_set = set(granted)
        missing = [scope for scope in required if scope not in granted_set]
        if missing:
            raise DiscordMissingScopesException(missing)

    async def _exchange_code(
        self, code: str, redirect_uri: str
    ) -> DiscordTokenResponse:
        try:
            async with self._client() as client:
                async with client.post(
                    self._token_url,
                    data={
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": redirect_uri,
                    },
                ) as response:
                    if response.status != 200:
                        body = await response.text()
                        self._logger.warning(
                            "Discord token exchange failed with status %s: %s",
                            response.status,
                            body,
                        )
                        raise DiscordAuthException(
                            "Discord token exchange failed"
                        )
                    return DiscordTokenResponse.model_validate(
                        await response.json()
                    )
        except DiscordAuthException:
            raise
        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
            ValidationError,
        ) as exc:
            self._logger.warning("Discord token exchange failed: %s", exc)
            raise DiscordAuthException("Discord token exchange failed") from exc

    async def exchange_code(self, code: str) -> DiscordTokenResponse:
        """Exchange a Discord user authorization code for an access token."""
        return await self._exchange_code(code, self._redirect_uri)

    async def exchange_bot_code(self, code: str) -> DiscordTokenResponse:
        """Exchange a Discord bot authorization code for an access token."""
        return await self._exchange_code(code, self._bot_redirect_uri)

    async def refresh_token(self, refresh_token: str) -> DiscordTokenResponse:
        """Refresh a Discord user access token."""
        try:
            async with self._client() as client:
                async with client.post(
                    self._token_url,
                    data={
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "grant_type": "refresh_token",
                        "refresh_token": refresh_token,
                    },
                ) as response:
                    if response.status != 200:
                        body = await response.text()
                        self._logger.warning(
                            "Discord token refresh failed with status %s: %s",
                            response.status,
                            body,
                        )
                        raise DiscordAuthException(
                            "Discord token refresh failed"
                        )
                    return DiscordTokenResponse.model_validate(
                        await response.json()
                    )
        except DiscordAuthException:
            raise
        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
            ValidationError,
        ) as exc:
            self._logger.warning("Discord token refresh failed: %s", exc)
            raise DiscordAuthException("Discord token refresh failed") from exc

    async def fetch_profile(self, access_token: str) -> DiscordUserResponse:
        """Fetch the Discord profile for the given access token."""
        try:
            async with self._client() as client:
                async with client.get(
                    self._users_me_url,
                    headers={"Authorization": f"Bearer {access_token}"},
                ) as response:
                    if response.status != 200:
                        body = await response.text()
                        self._logger.warning(
                            "Discord profile fetch failed with status %s: %s",
                            response.status,
                            body,
                        )
                        raise DiscordAuthException(
                            "Discord profile fetch failed"
                        )
                    return DiscordUserResponse.model_validate(
                        await response.json()
                    )
        except DiscordAuthException:
            raise
        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
            ValidationError,
        ) as exc:
            self._logger.warning("Discord profile fetch failed: %s", exc)
            raise DiscordAuthException("Discord profile fetch failed") from exc

    fetch_identity = fetch_profile

    async def fetch_guilds(self, access_token: str) -> list[dict]:
        """Fetch the guilds the connected Discord account can access."""
        try:
            async with self._client() as client:
                async with client.get(
                    self._users_me_guilds_url,
                    headers={"Authorization": f"Bearer {access_token}"},
                ) as response:
                    if response.status != 200:
                        body = await response.text()
                        self._logger.warning(
                            "Discord guild fetch failed with status %s: %s",
                            response.status,
                            body,
                        )
                        raise DiscordAuthException(
                            "Discord guild fetch failed"
                        )
                    data = await response.json()
                    return list(data) if isinstance(data, list) else []
        except DiscordAuthException:
            raise
        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
        ) as exc:
            self._logger.warning("Discord guild fetch failed: %s", exc)
            raise DiscordAuthException("Discord guild fetch failed") from exc

    async def connect(
        self,
        user_id: uuid.UUID,
        code: str,
        db_sess: AsyncSession,
    ) -> PlatformTokenResponse:
        """Link a user's Discord account by storing the exchanged token."""
        tokens = await self._exchange_code(code, self._redirect_uri)
        scopes = self.parse_scopes(tokens.scope)
        self._require_scopes(scopes, self._scopes)

        profile = await self.fetch_profile(tokens.access_token)
        now = get_datetime()
        expires_at = now + timedelta(seconds=tokens.expires_in)

        user = await db_sess.get(User, user_id)
        if user is None:
            raise UserNotFoundException()

        platform_token = await db_sess.scalar(
            sa.select(PlatformToken).where(
                PlatformToken.user_id == user_id,
                PlatformToken.platform == ModeratorPlatform.DISCORD,
            )
        )
        if platform_token is None:
            platform_token = PlatformToken(
                user_id=user_id,
                platform=ModeratorPlatform.DISCORD,
                token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                platform_user_id=profile.id,
                platform_login=profile.username,
                scopes=scopes,
                expires_at=expires_at,
            )
            db_sess.add(platform_token)
        else:
            platform_token.token = tokens.access_token
            platform_token.refresh_token = tokens.refresh_token
            platform_token.platform_user_id = profile.id
            platform_token.platform_login = profile.username
            platform_token.scopes = scopes
            platform_token.expires_at = expires_at

        user.discord_oauth_payload = json.dumps(
            {
                "access_token": tokens.access_token,
                "token_type": tokens.token_type,
                "expires_in": tokens.expires_in,
                "refresh_token": tokens.refresh_token,
                "scope": " ".join(scopes),
                "scopes": scopes,
                "created_at": now.timestamp(),
                "expires_at": expires_at.timestamp(),
                "user": {
                    "id": profile.id,
                    "username": profile.username,
                },
            }
        )

        await db_sess.flush()
        await db_sess.refresh(platform_token)
        return PlatformTokenResponse.from_model(platform_token)

    async def handle_callback(
        self,
        code: str,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> PlatformTokenResponse:
        return await self.connect(user_id, code, db_sess)

    async def connect_bot(
        self,
        user_id: uuid.UUID,
        code: str,
        db_sess: AsyncSession,
        *,
        guild_id: str | None = None,
    ) -> DiscordBotAuthorizationResponse:
        """Handle the bot install callback and persist the authorization."""
        tokens = await self._exchange_code(code, self._bot_redirect_uri)
        scopes = self.parse_scopes(tokens.scope)
        guild = tokens.guild if isinstance(tokens.guild, dict) else None
        resolved_guild_id = guild_id or (
            str(guild.get("id")) if guild and guild.get("id") is not None else None
        )

        user = await db_sess.get(User, user_id)
        if user is None:
            raise UserNotFoundException()

        now = get_datetime()
        expires_at = now + timedelta(seconds=tokens.expires_in)
        authorization = await db_sess.scalar(
            sa.select(DiscordBotAuthorization).where(
                DiscordBotAuthorization.user_id == user_id
            )
        )
        if authorization is None:
            authorization = DiscordBotAuthorization(
                user_id=user_id,
                guild_id=resolved_guild_id,
                token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                scopes=scopes,
                expires_at=expires_at,
            )
            db_sess.add(authorization)
        else:
            authorization.guild_id = resolved_guild_id
            authorization.token = tokens.access_token
            authorization.refresh_token = tokens.refresh_token
            authorization.scopes = scopes
            authorization.expires_at = expires_at

        await db_sess.flush()
        await db_sess.refresh(authorization)
        return DiscordBotAuthorizationResponse.from_model(authorization)

    async def handle_bot_callback(
        self,
        code: str,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        guild_id: str | None = None,
    ) -> DiscordBotAuthorizationResponse:
        return await self.connect_bot(
            user_id, code, db_sess, guild_id=guild_id
        )
