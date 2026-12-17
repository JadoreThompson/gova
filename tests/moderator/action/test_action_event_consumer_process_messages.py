import uuid
from unittest.mock import AsyncMock

import pytest
from aiokafka import TopicPartition

from moderator.event import DiscordActionRequestedEvent

from .consumer_util import make_consumer, make_kafka_consumer, make_record
from .util import make_discord_event

TP0 = TopicPartition("moderator_actions", 0)
TP1 = TopicPartition("moderator_actions_retry", 0)


def _consumer(moderator_service, kafka, **kw):
    consumer = make_consumer(moderator_service, kafka_consumer=kafka, **kw)
    consumer.process_events = AsyncMock()
    return consumer


@pytest.mark.asyncio(loop_scope="session")
async def test_processes_the_batch_then_commits_offsets_per_partition(
    moderator_service,
):
    events = [make_discord_event(uuid.uuid4()) for _ in range(3)]
    kafka = make_kafka_consumer(
        {
            TP0: [make_record(events[0], offset=7), make_record(events[1], offset=8)],
            TP1: [make_record(events[2], topic=TP1.topic, offset=2)],
        }
    )
    consumer = _consumer(moderator_service, kafka, batch_size=10)

    processed = await consumer.process_messages()

    assert processed == 3
    kafka.getmany.assert_awaited_once_with(timeout_ms=1000, max_records=10)
    [parsed] = consumer.process_events.await_args.args
    assert [event.action.id for event in parsed] == [e.action.id for e in events]
    assert all(isinstance(event, DiscordActionRequestedEvent) for event in parsed)
    kafka.commit.assert_awaited_once_with({TP0: 9, TP1: 3})


@pytest.mark.asyncio(loop_scope="session")
async def test_does_not_commit_before_processing_completes(moderator_service):
    kafka = make_kafka_consumer({TP0: [make_record(make_discord_event(uuid.uuid4()))]})
    consumer = _consumer(moderator_service, kafka)
    order = []
    consumer.process_events.side_effect = lambda _: order.append("process")
    kafka.commit.side_effect = lambda _: order.append("commit")

    await consumer.process_messages()

    assert order == ["process", "commit"]


@pytest.mark.asyncio(loop_scope="session")
async def test_failed_batch_is_rewound_and_not_committed(moderator_service):
    kafka = make_kafka_consumer(
        {
            TP0: [
                make_record(make_discord_event(uuid.uuid4()), offset=4),
                make_record(make_discord_event(uuid.uuid4()), offset=5),
            ],
            TP1: [make_record(make_discord_event(uuid.uuid4()), offset=9)],
        }
    )
    consumer = _consumer(moderator_service, kafka)
    consumer.process_events.side_effect = RuntimeError("database unavailable")

    with pytest.raises(RuntimeError):
        await consumer.process_messages()

    kafka.commit.assert_not_awaited()
    assert sorted(call.args for call in kafka.seek.call_args_list) == sorted(
        [(TP0, 4), (TP1, 9)]
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_invalid_records_are_skipped_and_committed(moderator_service):
    valid = make_discord_event(uuid.uuid4())
    kafka = make_kafka_consumer(
        {
            TP0: [
                make_record(b"not json", offset=0),
                make_record(b'{"type": "start"}', offset=1),
                make_record(valid, offset=2),
            ]
        }
    )
    consumer = _consumer(moderator_service, kafka)

    assert await consumer.process_messages() == 3

    [parsed] = consumer.process_events.await_args.args
    assert [event.action.id for event in parsed] == [valid.action.id]
    kafka.commit.assert_awaited_once_with({TP0: 3})


@pytest.mark.asyncio(loop_scope="session")
async def test_empty_poll_neither_processes_nor_commits(moderator_service):
    kafka = make_kafka_consumer({}, {TP0: []})
    consumer = _consumer(moderator_service, kafka)

    assert await consumer.process_messages() == 0
    assert await consumer.process_messages() == 0

    consumer.process_events.assert_not_awaited()
    kafka.commit.assert_not_awaited()


def test_rejects_invalid_batch_settings(moderator_service):
    with pytest.raises(ValueError):
        make_consumer(moderator_service, batch_size=0)
