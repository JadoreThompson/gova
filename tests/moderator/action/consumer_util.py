import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import sqlalchemy as sa
from aiokafka import TopicPartition

from core.db.session import get_db_session
from event.dlq import DeadLetterRouter
from event.model import EventOutbox
from event.publisher import AIOKafkaEventPublisher
from moderator.enums import ModeratorPlatform
from moderator.executor.base import PlatformActionExecutor
from moderator.executor.schema import ActionResult
from moderator.service.action_consumer import ActionEventConsumer
from moderator.service.audit import ModeratorActionAuditService

from .util import make_action_service

RETRY_TOPIC = "test_moderator_actions_retry"
DLQ_TOPIC = "test_moderator_actions_dlq"
MAX_ATTEMPTS = 3

PERFORMED = ActionResult(performed=True, success=True)
ALREADY_PERFORMED = ActionResult(performed=False, success=True)
FAILED = ActionResult(performed=True, success=False, error_msg="boom")


class FakeExecutor(PlatformActionExecutor):
    """Records every call; returns ``results`` in order, repeating the last."""

    def __init__(self, *results: ActionResult | Exception) -> None:
        self.calls: list[tuple] = []
        self._results = list(results) or [PERFORMED]

    async def execute_action(self, action, *args, **kwargs) -> ActionResult:
        self.calls.append((action, args, kwargs))
        result = self._results.pop(0) if len(self._results) > 1 else self._results[0]
        if isinstance(result, Exception):
            raise result
        return result


def make_consumer(
    moderator_service,
    executor: PlatformActionExecutor | None = None,
    *,
    kafka_consumer=None,
    audit_service: ModeratorActionAuditService | None = None,
    platform: ModeratorPlatform = ModeratorPlatform.DISCORD,
    batch_size: int = 100,
) -> ActionEventConsumer:
    return ActionEventConsumer(
        kafka_consumer=kafka_consumer or MagicMock(),
        executors={platform: executor} if executor is not None else {},
        action_service=make_action_service(moderator_service),
        audit_service=audit_service or ModeratorActionAuditService(),
        dead_letter_router=DeadLetterRouter(
            AIOKafkaEventPublisher(),
            retry_topic=RETRY_TOPIC,
            dlq_topic=DLQ_TOPIC,
            max_attempts=MAX_ATTEMPTS,
        ),
        batch_size=batch_size,
    )


async def outbox_topics(action_id: uuid.UUID) -> list[str]:
    """Topics of the outbox events published for ``action_id``."""
    async with get_db_session() as db_sess:
        result = await db_sess.scalars(
            sa.select(EventOutbox.topic)
            .where(EventOutbox.payload.contains(str(action_id)))
            .order_by(EventOutbox.created_at)
        )
        return list(result.all())


def make_record(event, *, topic="moderator_actions", partition=0, offset=0):
    payload = event if isinstance(event, bytes) else event.model_dump_json().encode()
    return SimpleNamespace(
        topic=topic, partition=partition, offset=offset, value=payload
    )


def make_kafka_consumer(*batches: dict[TopicPartition, list]) -> MagicMock:
    """Mocked AIOKafkaConsumer whose getmany returns ``batches`` in turn."""
    kafka = MagicMock()
    kafka.getmany = AsyncMock(side_effect=list(batches) + [{}] * 5)
    kafka.commit = AsyncMock()
    kafka.seek = MagicMock()
    return kafka


async def outbox_payloads(action_id: uuid.UUID, topic: str) -> list[str]:
    async with get_db_session() as db_sess:
        result = await db_sess.scalars(
            sa.select(EventOutbox.payload).where(
                EventOutbox.topic == topic,
                EventOutbox.payload.contains(str(action_id)),
            )
        )
        return list(result.all())
