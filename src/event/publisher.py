from abc import ABC, abstractmethod
import uuid

from aiokafka import AIOKafkaProducer
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from config import KAFKA_CHANNEL_MESSAGES_TOPIC
from event.kafka import AIOKafkaProducerFactory
from event.model import EventOutbox
from moderator.service.schema import ChannelMessage


class EventPublisher(ABC):
    @abstractmethod
    async def publish(
        self, event: BaseModel, topic: str, db_sess: AsyncSession
    ) -> None: ...

    @abstractmethod
    async def publish_channel_message(
        self,
        message: ChannelMessage,
        topic: str = KAFKA_CHANNEL_MESSAGES_TOPIC,
    ) -> None: ...


class AIOKafkaEventPublisher(EventPublisher):
    def __init__(self, kafka_producer: AIOKafkaProducer | None = None) -> None:
        self._kafka_producer = kafka_producer
        self._producer_started = False

    async def publish(
        self, event: BaseModel, topic: str, db_sess: AsyncSession
    ) -> None:
        moderator_id = getattr(event, "moderator_id", None)
        db_sess.add(
            EventOutbox(
                id=uuid.uuid4(),
                topic=topic,
                payload=event.model_dump_json(),
                message_key=str(moderator_id) if moderator_id is not None else None,
            )
        )

    async def publish_channel_message(
        self,
        message: ChannelMessage,
        topic: str = KAFKA_CHANNEL_MESSAGES_TOPIC,
    ) -> None:
        if self._kafka_producer is None:
            raise RuntimeError("Kafka producer has not been initialised")

        await self._kafka_producer.send_and_wait(
            topic,
            message.model_dump_json().encode("utf-8"),
            key=message.platform_community_id.encode("utf-8"),
        )
