import asyncio
import logging

from aiokafka import AIOKafkaConsumer, ConsumerRecord
from pydantic import ValidationError

from config import KAFKA_CHANNEL_MESSAGES_GROUP_ID, KAFKA_CHANNEL_MESSAGES_TOPIC
from event.kafka import AIOKafkaConsumerFactory
from moderator.adapter.base import PlatformAdapter
from moderator.enums import ModeratorPlatform
from moderator.registry import ModeratorRegistry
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

    async def _handle_record(self, record: ConsumerRecord) -> bool:
        try:
            message = ChannelMessage.model_validate_json(record.value)
        except (ValidationError, ValueError, TypeError):
            self._logger.warning("Ignoring invalid channel message event")
            return False

        await self.handle_message(message)
        return True

    async def consume_once(self) -> int:
        consumer = self._ensure_consumer()
        result = await consumer.getmany(
            timeout_ms=max(1, int(self._interval * 1000)),
            max_records=self._batch_size,
        )

        processed = 0
        for records in result.values():
            for record in records:
                if await self._handle_record(record):
                    processed += 1

        if processed:
            await consumer.commit()
        return processed

    async def run(self) -> None:
        await self.start()
        try:
            while True:
                processed = await self.consume_once()
                if processed == 0:
                    await asyncio.sleep(self._interval)
        finally:
            await self.stop()
