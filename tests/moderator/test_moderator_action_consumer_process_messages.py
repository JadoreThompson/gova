from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from event.publisher import EventPublisher
from moderator.action.consumer import ModeratorActionConsumer
from moderator.action.service import ModeratorActionService
from moderator.adapter.executor import PlatformActionExecutor


@pytest.mark.asyncio(loop_scope="session")
async def test_process_messages_commits_only_after_success():
    record = SimpleNamespace(value=b"{}")
    kafka_consumer = AsyncMock()
    kafka_consumer.getmany.return_value = {0: [record]}
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))
    consumer = ModeratorActionConsumer(
        kafka_consumer=kafka_consumer,
        action_service=service,
        discord_executor=AsyncMock(spec=PlatformActionExecutor),
        twitch_executor=AsyncMock(spec=PlatformActionExecutor),
    )
    consumer.process_records = AsyncMock()

    processed = await consumer.process_messages()

    assert processed == 1
    kafka_consumer.commit.assert_awaited_once()
    assert consumer._pending_records == []


@pytest.mark.asyncio(loop_scope="session")
async def test_process_messages_retries_pending_batch_without_committing():
    record = SimpleNamespace(value=b"{}")
    kafka_consumer = AsyncMock()
    kafka_consumer.getmany.return_value = {0: [record]}
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))
    consumer = ModeratorActionConsumer(
        kafka_consumer=kafka_consumer,
        action_service=service,
        discord_executor=AsyncMock(spec=PlatformActionExecutor),
        twitch_executor=AsyncMock(spec=PlatformActionExecutor),
    )
    consumer.process_records = AsyncMock(side_effect=[RuntimeError("db down"), None])

    with pytest.raises(RuntimeError):
        await consumer.process_messages()

    kafka_consumer.commit.assert_not_awaited()
    assert consumer._pending_records == [record]

    processed = await consumer.process_messages()

    assert processed == 1
    assert kafka_consumer.getmany.await_count == 1
    kafka_consumer.commit.assert_awaited_once()
    assert consumer._pending_records == []
