import asyncio
import logging

from aiokafka import AIOKafkaConsumer, ConsumerRecord
from pydantic import ValidationError

from config import KAFKA_CHANNEL_MESSAGES_GROUP_ID, KAFKA_CHANNEL_MESSAGES_TOPIC
from core.db.session import get_db_session
from event.kafka import AIOKafkaConsumerFactory
from event.publisher import EventPublisher
from moderator.adapter.base import PlatformAdapter
from moderator.service.base import BaseModeratorService
from moderator.conversation.manager import ConversationManager
from moderator.enums import ModeratorPlatform
from moderator.registry import ModeratorRegistry
from moderator.schema import ModeratorResponse
from moderator.service.discord import DiscordModeratorService
from moderator.service.moderator import ModeratorService
from moderator.service.schema import ChannelMessage


class ChannelMessageConsumer:
    """Consumes channel messages and delegates moderation to platform adapters."""

    def __init__(
        self,
        registry: ModeratorRegistry,
        discord_adapter: PlatformAdapter | None = None,
        twitch_adapter: PlatformAdapter | None = None,
        kafka_consumer: AIOKafkaConsumer | None = None,
        *,
        moderator_service: ModeratorService | None = None,
        event_publisher: EventPublisher | None = None,
        topic: str = KAFKA_CHANNEL_MESSAGES_TOPIC,
        group_id: str = KAFKA_CHANNEL_MESSAGES_GROUP_ID,
        batch_size: int = 100,
        interval: float = 1.0,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be greater than zero")
        if interval <= 0:
            raise ValueError("interval must be greater than zero")

        self._registry = registry
        self._discord_adapter = discord_adapter
        self._twitch_adapter = twitch_adapter
        self._kafka_consumer = kafka_consumer
        self._moderator_service = moderator_service
        self._event_publisher = event_publisher
        self._topic = topic
        self._group_id = group_id
        self._batch_size = batch_size
        self._interval = interval
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def topic(self) -> str:
        return self._topic

    @property
    def group_id(self) -> str:
        return self._group_id

    @property
    def batch_size(self) -> int:
        return self._batch_size

    @property
    def interval(self) -> float:
        return self._interval

    def _ensure_consumer(self) -> AIOKafkaConsumer:
        if self._kafka_consumer is None:
            self._kafka_consumer = AIOKafkaConsumerFactory.create(
                self._topic,
                self._group_id,
                auto_offset_reset="earliest",
            )
        return self._kafka_consumer

    async def load_moderators_for_messages(
        self, messages: list[ChannelMessage]
    ) -> int:
        if self._moderator_service is None:
            return 0

        missing: list[tuple[ModeratorPlatform, str]] = []
        seen: set[tuple[ModeratorPlatform, str]] = set()
        for message in messages:
            key = (message.platform, message.platform_community_id)
            if key in seen:
                continue
            seen.add(key)
            try:
                self._registry.get_by_platform_community(*key)
            except ValueError:
                missing.append(key)

        if not missing:
            return 0

        async with get_db_session() as db_sess:
            moderators = await self._moderator_service.list_by_platform_communities(
                missing, db_sess
            )

        loaded = 0
        for moderator in moderators:
            try:
                service = self._create_moderator(moderator)
            except ValueError:
                self._logger.warning(
                    "Skipping moderator '%s' with unsupported platform '%s'",
                    moderator.id,
                    moderator.platform,
                )
                continue

            self._registry.add(service)
            loaded += 1

        return loaded

    def _create_moderator(
        self, moderator: ModeratorResponse
    ) -> BaseModeratorService:
        if moderator.platform == ModeratorPlatform.DISCORD:
            if self._event_publisher is None:
                raise ValueError(
                    "event_publisher is required to construct platform moderators"
                )
            return DiscordModeratorService(
                id=moderator.id,
                conversation_manager=ConversationManager(),
                guild_id=int(moderator.platform_community_id),
                policy=moderator.community_policy,
                event_publisher=self._event_publisher,
            )
        raise ValueError(f"Unsupported platform: {moderator.platform}")

    async def start(self) -> None:
        await self._ensure_consumer().start()

    async def stop(self) -> None:
        await self._ensure_consumer().stop()

    async def handle_message(self, message: ChannelMessage) -> None:
        try:
            moderator = self._registry.get_by_platform_community(
                message.platform, message.platform_community_id
            )
        except ValueError:
            self._logger.warning(
                "No moderator registered for platform '%s' community '%s'",
                message.platform,
                message.platform_community_id,
            )
            return

        if message.platform == ModeratorPlatform.DISCORD:
            adapter = self._discord_adapter
        elif message.platform == ModeratorPlatform.TWITCH:
            adapter = self._twitch_adapter
        else:
            self._logger.warning(
                "Unsupported channel message platform '%s'", message.platform
            )
            return

        if adapter is None:
            self._logger.warning(
                "No adapter configured for platform '%s'", message.platform
            )
            return

        try:
            await adapter.process_message(message, moderator)
        except Exception:
            self._logger.exception(
                "Failed to moderate message '%s' from platform '%s'",
                message.message_id,
                message.platform,
            )

    def _parse_record(self, record: ConsumerRecord) -> ChannelMessage | None:
        try:
            return ChannelMessage.model_validate_json(record.value)
        except (ValidationError, ValueError, TypeError):
            self._logger.warning("Ignoring invalid channel message event")
            return None

    async def process_messages(self) -> int:
        consumer = self._ensure_consumer()
        result = await consumer.getmany(
            timeout_ms=max(1, int(self._interval * 1000)),
            max_records=self._batch_size,
        )

        messages: list[ChannelMessage] = []
        for records in result.values():
            for record in records:
                message = self._parse_record(record)
                if message is not None:
                    messages.append(message)

        if not messages:
            return 0

        await self.load_moderators_for_messages(messages)

        for message in messages:
            await self.handle_message(message)

        await consumer.commit()
        return len(messages)

    async def run(self) -> None:
        await self.start()
        try:
            while True:
                processed = await self.process_messages()
                if processed == 0:
                    await asyncio.sleep(self._interval)
        finally:
            await self.stop()
