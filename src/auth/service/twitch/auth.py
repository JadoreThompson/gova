import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlencode

import aiohttp
import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from auth.event import TwitchSubscriptionRequestedEvent
from auth.exception import TwitchAuthException
from auth.model import PlatformToken
from auth.schema import (
    PlatformTokenResponse,
    TwitchTokenResponse,
    TwitchUserResponse,
)
from config import (
    KAFKA_TWITCH_EVENTS_TOPIC,
    TWITCH_CLIENT_ID,
    TWITCH_CLIENT_SECRET,
    TWITCH_REDIRECT_URI,
)
from event.publisher import EventPublisher
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform

TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TWITCH_AUTHORIZE_URL = "https://id.twitch.tv/oauth2/authorize"
TWITCH_USERS_URL = "https://api.twitch.tv/helix/users"
TWITCH_OAUTH_SCOPES = (
    "user:read:chat",
    "user:write:chat",
    "user:bot",
    "channel:bot",
    "moderator:manage:banned_users",
)


class TwitchAuthService:
    def __init__(
        self,
        event_publisher: EventPublisher | None = None,
        *,
        client_id: str = TWITCH_CLIENT_ID,
        client_secret: str = TWITCH_CLIENT_SECRET,
        redirect_uri: str = TWITCH_REDIRECT_URI,
        token_url: str = TWITCH_TOKEN_URL,
        authorize_url: str = TWITCH_AUTHORIZE_URL,
        users_url: str = TWITCH_USERS_URL,
        scopes: tuple[str, ...] = TWITCH_OAUTH_SCOPES,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        self._event_publisher = event_publisher
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        self._token_url = token_url
        self._authorize_url = authorize_url
        self._users_url = users_url
        self._scopes = tuple(scopes)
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

    def build_authorize_url(self, state: str | None = None) -> str:
        """Build the Twitch authorization URL for the required scopes."""
        params = {
            "client_id": self._client_id,
            "redirect_uri": self._redirect_uri,
            "response_type": "code",
            "scope": " ".join(self._scopes),
        }
        if state:
            params["state"] = state
        return f"{self._authorize_url}?{urlencode(params)}"

    def generate_oauth_url(
        self, *, state: str | None = None, force_verify: bool = False
    ) -> str:
        return self.build_authorize_url(state=state)

    async def exchange_code(self, code: str) -> TwitchTokenResponse:
        """Exchange a Twitch authorization code for an access token."""
        try:
            async with self._client() as client:
                async with client.post(
                    self._token_url,
                    data={
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "code": code,
                        "grant_type": "authorization_code",
                        "redirect_uri": self._redirect_uri,
                    },
                ) as response:
                    if response.status != 200:
                        body = await response.text()
                        self._logger.warning(
                            "Twitch token exchange failed with status %s: %s",
                            response.status,
                            body,
                        )
                        raise TwitchAuthException(
                            "Twitch token exchange failed"
                        )
                    return TwitchTokenResponse.model_validate(
                        await response.json()
                    )
        except TwitchAuthException:
            raise
        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
            ValidationError,
        ) as exc:
            self._logger.warning("Twitch token exchange failed: %s", exc)
            raise TwitchAuthException("Twitch token exchange failed") from exc

    async def refresh_token(self, refresh_token: str) -> TwitchTokenResponse:
        """Refresh a Twitch user access token."""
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
                            "Twitch token refresh failed with status %s: %s",
                            response.status,
                            body,
                        )
                        raise TwitchAuthException(
                            "Twitch token refresh failed"
                        )
                    return TwitchTokenResponse.model_validate(
                        await response.json()
                    )
        except TwitchAuthException:
            raise
        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
            ValidationError,
        ) as exc:
            self._logger.warning("Twitch token refresh failed: %s", exc)
            raise TwitchAuthException("Twitch token refresh failed") from exc

    async def fetch_profile(self, access_token: str) -> TwitchUserResponse:
        """Fetch the Twitch profile for the given access token."""
        try:
            async with self._client() as client:
                async with client.get(
                    self._users_url,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Client-Id": self._client_id,
                    },
                ) as response:
                    if response.status != 200:
                        body = await response.text()
                        self._logger.warning(
                            "Twitch profile fetch failed with status %s: %s",
                            response.status,
                            body,
                        )
                        raise TwitchAuthException(
                            "Twitch profile fetch failed"
                        )
                    payload = await response.json()
                    data = (
                        payload.get("data", [])
                        if isinstance(payload, dict)
                        else []
                    )
                    if not isinstance(data, list) or not data:
                        raise TwitchAuthException(
                            "Twitch profile fetch failed"
                        )
                    return TwitchUserResponse.model_validate(data[0])
        except TwitchAuthException:
            raise
        except (
            aiohttp.ClientError,
            TimeoutError,
            ValueError,
            ValidationError,
        ) as exc:
            self._logger.warning("Twitch profile fetch failed: %s", exc)
            raise TwitchAuthException("Twitch profile fetch failed") from exc

    async def connect(
        self,
        user_id: uuid.UUID,
        code: str,
        db_sess: AsyncSession,
    ) -> PlatformTokenResponse:
        """Link a user's Twitch account by storing the exchanged tokens."""
        tokens = await self.exchange_code(code)
        scopes = (
            [s for s in tokens.scope.split(" ") if s]
            if isinstance(tokens.scope, str)
            else list(tokens.scope)
        )
        profile = await self.fetch_profile(tokens.access_token)
        expires_at = get_datetime() + timedelta(seconds=tokens.expires_in)

        platform_token = await db_sess.scalar(
            sa.select(PlatformToken).where(
                PlatformToken.user_id == user_id,
                PlatformToken.platform == ModeratorPlatform.TWITCH,
            )
        )
        if platform_token is None:
            platform_token = PlatformToken(
                user_id=user_id,
                platform=ModeratorPlatform.TWITCH,
                token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                platform_user_id=profile.id,
                platform_login=profile.login,
                scopes=scopes,
                expires_at=expires_at,
            )
            db_sess.add(platform_token)
        else:
            platform_token.token = tokens.access_token
            platform_token.refresh_token = tokens.refresh_token
            platform_token.platform_user_id = profile.id
            platform_token.platform_login = profile.login
            platform_token.scopes = scopes
            platform_token.expires_at = expires_at

        await db_sess.flush()
        await db_sess.refresh(platform_token)

        if self._event_publisher is not None:
            event = TwitchSubscriptionRequestedEvent(
                platform_token_id=platform_token.id
            )
            await self._event_publisher.publish(
                event, KAFKA_TWITCH_EVENTS_TOPIC, db_sess
            )

        return PlatformTokenResponse.from_model(platform_token)

    async def handle_callback(
        self,
        code: str,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> PlatformTokenResponse:
        return await self.connect(user_id, code, db_sess)


TwitchOAuthService = TwitchAuthService
