import logging

import twitchio

from event.publisher import EventPublisher
from moderator.enums import ModeratorPlatform
from moderator.pipeline.base import IngestionPipeline
from moderator.service.schema import ChannelMessage

# TODO: Create twitch account for bot and update env variables
class TwitchIngestionPipeline(IngestionPipeline):
    def __init__(
        self, client: twitchio.AutoClient, event_publisher: EventPublisher
    ) -> None:
        self._client = client
        self._event_publisher = event_publisher
        self._platform = ModeratorPlatform.TWITCH
        self._events_assigned = False
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def platform(self) -> ModeratorPlatform:
        return self._platform

    async def run(self):
        self._assign_events()
        await self._client.start(with_adapter=False, save_tokens=False)

    def _assign_events(self):
        if self._events_assigned:
            return
        self._client.add_listener(self._on_chat_message, event="event_message")
        self._events_assigned = True

    async def _on_chat_message(self, message: twitchio.ChatMessage) -> None:
        await self.handle_message(message)

    async def handle_message(self, message: twitchio.ChatMessage) -> None:
        if message.chatter.id == self._client.bot_id:
            return
        
        channel_message = ChannelMessage.from_twitch_message(message)
        await self._event_publisher.publish_channel_message(channel_message)
