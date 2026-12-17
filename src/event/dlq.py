from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from event.publisher import EventPublisher


class DeadLetterRouter:
    """Routes failed events to a retry topic until they run out of attempts,
    then to a dead-letter topic.

    Events go through the transactional outbox, so routing a failure commits
    atomically with whatever state the caller persists in ``db_sess``.
    """

    def __init__(
        self,
        event_publisher: EventPublisher,
        retry_topic: str,
        dlq_topic: str,
        max_attempts: int,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be greater than zero")

        self._event_publisher = event_publisher
        self._retry_topic = retry_topic
        self._dlq_topic = dlq_topic
        self._max_attempts = max_attempts

    @property
    def max_attempts(self) -> int:
        return self._max_attempts

    def is_exhausted(self, attempts: int) -> bool:
        return attempts >= self._max_attempts

    async def route(
        self, event: BaseModel, attempts: int, db_sess: AsyncSession
    ) -> bool:
        """Publishes ``event`` for retry, or to the DLQ once ``attempts`` has
        reached the maximum. Returns whether it was dead-lettered."""
        exhausted = self.is_exhausted(attempts)
        topic = self._dlq_topic if exhausted else self._retry_topic
        await self._event_publisher.publish(event, topic, db_sess)
        return exhausted
