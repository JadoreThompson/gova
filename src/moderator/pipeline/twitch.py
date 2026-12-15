import logging

import twitchio

from config import TWITCH_CONDUIT_SHARD_COUNT
from event.publisher import EventPublisher
from moderator.enums import ModeratorPlatform
from moderator.pipeline.base import IngestionPipeline
from moderator.service.schema import ChannelMessage


class TwitchIngestionPipeline(IngestionPipeline):
    def __init__(
        self,
        client: twitchio.AutoClient,
        event_publisher: EventPublisher,
        worker_id: str | None = None,
        conduit_id: str | None = None,
        shard_count: int = TWITCH_CONDUIT_SHARD_COUNT,
    ) -> None:
        if shard_count < 1:
            raise ValueError("shard_count must be greater than zero")

        self._client = client
        self._event_publisher = event_publisher
        self._worker_id = worker_id
        self._conduit_id = conduit_id
        self._shard_count = shard_count
        self._platform = ModeratorPlatform.TWITCH
        self._events_assigned = False
        self._logger = logging.getLogger(self.__class__.__name__)

    def set_worker_id(self, worker_id: str):
        if self._worker_id:
            raise ValueError("Cannot reassign value for worker id")
        self._worker_id = worker_id

    @property
    def platform(self) -> ModeratorPlatform:
        return self._platform

    @property
    def conduit_id(self) -> str | None:
        return self._conduit_id

    async def run(self):
        self._assign_events()
        await self._ensure_conduit()
        await self._client.start(with_adapter=False)

    def _assign_events(self):
        if self._events_assigned:
            return
        self._client.add_listener(self._on_chat_message, event="event_message")
        self._events_assigned = True

    async def _on_chat_message(self, message: twitchio.ChatMessage) -> None:
        await self.handle_message(message)

    async def handle_message(self, message: twitchio.ChatMessage) -> None:
        channel_message = ChannelMessage.from_twitch_message(message)
        await self._event_publisher.publish_channel_message(channel_message)

    async def _ensure_conduit(self) -> str:
        if self._conduit_id is None:
            conduits = await self._client.fetch_conduits()
            if conduits:
                conduit = conduits[0]
                self._logger.info("Using existing Twitch conduit '%s'", conduit.id)
            else:
                conduit = await self._client.create_conduit(self._shard_count)
                self._logger.info(
                    "Created Twitch conduit '%s' with %d shard(s)",
                    conduit.id,
                    self._shard_count,
                )
            self._conduit_id = conduit.id

        if isinstance(self._client, twitchio.AutoClient):
            self._client._conduit_id = self._conduit_id
        return self._conduit_id
