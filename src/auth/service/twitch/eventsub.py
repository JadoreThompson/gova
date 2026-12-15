import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import aiohttp

from auth.service.twitch.schema import TwitchChatSubscription
from config import (
    TWITCH_APP_ACCESS_TOKEN,
    TWITCH_BOT_ID,
    TWITCH_CLIENT_ID,
    TWITCH_CONDUIT_SHARD_COUNT,
)

TWITCH_USERS_URL = "https://api.twitch.tv/helix/users"
TWITCH_EVENTSUB_SUBSCRIPTIONS_URL = "https://api.twitch.tv/helix/eventsub/subscriptions"
TWITCH_EVENTSUB_CONDUITS_URL = "https://api.twitch.tv/helix/eventsub/conduits"
TWITCH_CHAT_MESSAGE_EVENT_TYPE = "channel.chat.message"
TWITCH_CHAT_MESSAGE_VERSION = "1"


class TwitchEventSubService:
    """Manages conduit-backed EventSub subscriptions for connected accounts."""

    def __init__(
        self,
        *,
        app_token: str = TWITCH_APP_ACCESS_TOKEN,
        bot_id: str | None = TWITCH_BOT_ID,
        client_id: str = TWITCH_CLIENT_ID,
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        self._app_token = app_token
        self._bot_id = bot_id
        self._client_id = client_id
        self._session = session
        self._conduit_id: str | None = None
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def conduit_id(self) -> str | None:
        return self._conduit_id

    @asynccontextmanager
    async def _client(self) -> AsyncIterator[aiohttp.ClientSession]:
        if self._session is not None:
            yield self._session
            return
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            yield session

    def _require_app_token(self) -> None:
        if not self._app_token:
            raise RuntimeError(
                "TWITCH_APP_ACCESS_TOKEN is not set; cannot manage EventSub subscriptions"
            )

    def _headers(self, token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Client-Id": self._client_id,
        }

    async def ensure_conduit(self) -> str:
        """Fetch the app's EventSub conduit or create one on startup."""
        if self._conduit_id is not None:
            return self._conduit_id
        self._require_app_token()
        async with self._client() as client:
            self._conduit_id = await self._ensure_conduit(
                client, self._app_token
            )
        return self._conduit_id

    async def get_or_create_conduit(self) -> str:
        return await self.ensure_conduit()

    async def _ensure_conduit(
        self, client: aiohttp.ClientSession, app_token: str
    ) -> str:
        async with client.get(
            TWITCH_EVENTSUB_CONDUITS_URL,
            headers=self._headers(app_token),
        ) as response:
            response.raise_for_status()
            data = (await response.json()).get("data", [])

        if data:
            conduit_id = data[0]["id"]
            self._logger.info("Using existing EventSub conduit '%s'", conduit_id)
            return conduit_id

        async with client.post(
            TWITCH_EVENTSUB_CONDUITS_URL,
            headers=self._headers(app_token),
            json={"shard_count": TWITCH_CONDUIT_SHARD_COUNT},
        ) as response:
            response.raise_for_status()
            data = (await response.json()).get("data", [])

        if not data:
            raise RuntimeError("Twitch returned no conduit for the create request")
        conduit_id = data[0]["id"]
        self._logger.info("Created EventSub conduit '%s'", conduit_id)
        return conduit_id

    async def subscribe_chat_message(
        self, user_token: str
    ) -> TwitchChatSubscription:
        """Create the channel.chat.message subscription over the conduit."""
        if not self._bot_id:
            raise RuntimeError(
                "TWITCH_BOT_ID is not set; cannot create the chat message subscription"
            )
        self._require_app_token()
        if self._conduit_id is None:
            await self.ensure_conduit()

        async with self._client() as client:
            broadcaster_id = await self._fetch_broadcaster_id(client, user_token)
            return await self._create_chat_message_subscription(
                client,
                self._app_token,
                broadcaster_id,
                self._conduit_id,
            )

    async def subscribe(self, user_token: str) -> list[dict]:
        """Backward-compatible wrapper returning the raw subscription payloads."""
        result = await self.subscribe_chat_message(user_token)
        data = result.data
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            return data["data"]
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and data:
            return [data]
        return []

    async def cancel_subscription(self, subscription_id: str) -> bool:
        """Delete an EventSub subscription by its Twitch subscription id."""
        self._require_app_token()
        async with self._client() as client:
            async with client.delete(
                TWITCH_EVENTSUB_SUBSCRIPTIONS_URL,
                headers=self._headers(self._app_token),
                params={"id": subscription_id},
            ) as response:
                if response.status == 404:
                    self._logger.info(
                        "EventSub subscription '%s' was already removed",
                        subscription_id,
                    )
                    return False
                response.raise_for_status()
        self._logger.info("Deleted EventSub subscription '%s'", subscription_id)
        return True

    async def cancel_chat_message_subscription(
        self,
        subscription_id: str | None = None,
        user_token: str | None = None,
        broadcaster_user_id: str | None = None,
    ) -> bool:
        """Cancel a chat subscription by id, or look it up and delete it."""
        if subscription_id:
            return await self.cancel_subscription(subscription_id)

        self._require_app_token()
        async with self._client() as client:
            broadcaster_id = broadcaster_user_id or await self._fetch_broadcaster_id(
                client, user_token or ""
            )
            existing = await self._find_chat_message_subscription(
                client, self._app_token, broadcaster_id
            )

        if existing is None:
            return False
        return await self.cancel_subscription(existing["id"])

    async def _fetch_broadcaster_id(
        self, client: aiohttp.ClientSession, user_token: str
    ) -> str:
        async with client.get(
            TWITCH_USERS_URL,
            headers=self._headers(user_token),
        ) as response:
            response.raise_for_status()
            data = (await response.json()).get("data", [])
        if not data:
            raise RuntimeError("Twitch returned no user for the connected token")
        return data[0]["id"]

    async def _create_chat_message_subscription(
        self,
        client: aiohttp.ClientSession,
        app_token: str,
        broadcaster_id: str,
        conduit_id: str,
    ) -> TwitchChatSubscription:
        payload = {
            "type": TWITCH_CHAT_MESSAGE_EVENT_TYPE,
            "version": TWITCH_CHAT_MESSAGE_VERSION,
            "condition": {
                "broadcaster_user_id": broadcaster_id,
                "user_id": self._bot_id,
            },
            "transport": {"method": "conduit", "conduit_id": conduit_id},
        }
        async with client.post(
            TWITCH_EVENTSUB_SUBSCRIPTIONS_URL,
            headers=self._headers(app_token),
            json=payload,
        ) as response:
            status = response.status
            if status == 409:
                body = None
            else:
                response.raise_for_status()
                body = await response.json()

        if status == 409:
            existing = await self._find_chat_message_subscription(
                client, app_token, broadcaster_id
            )
            if existing is not None:
                self._logger.info(
                    "EventSub subscription '%s' already exists for condition %s",
                    existing.get("id"),
                    existing.get("condition"),
                )
                return TwitchChatSubscription(
                    broadcaster_user_id=broadcaster_id,
                    subscription_id=existing.get("id"),
                    created=False,
                    data=existing,
                )
            return TwitchChatSubscription(
                broadcaster_user_id=broadcaster_id,
                subscription_id=None,
                created=False,
                data={},
            )

        data = body.get("data", [])
        if not data:
            raise RuntimeError(
                f"Twitch returned no subscription for '{broadcaster_id}'"
            )
        subscription = data[0]
        subscription_id = subscription.get("id")
        self._logger.info(
            "Created EventSub subscription '%s' for %s",
            subscription_id,
            broadcaster_id,
        )
        return TwitchChatSubscription(
            broadcaster_user_id=broadcaster_id,
            subscription_id=subscription_id,
            created=True,
            data=body,
        )

    async def _find_chat_message_subscription(
        self,
        client: aiohttp.ClientSession,
        app_token: str,
        broadcaster_id: str,
    ) -> dict | None:
        async with client.get(
            TWITCH_EVENTSUB_SUBSCRIPTIONS_URL,
            headers=self._headers(app_token),
            params={"type": TWITCH_CHAT_MESSAGE_EVENT_TYPE},
        ) as response:
            response.raise_for_status()
            data = (await response.json()).get("data", [])

        for subscription in data:
            condition = subscription.get("condition", {})
            if (
                subscription.get("type") == TWITCH_CHAT_MESSAGE_EVENT_TYPE
                and condition.get("broadcaster_user_id") == broadcaster_id
                and condition.get("user_id") == self._bot_id
            ):
                return subscription
        return None
