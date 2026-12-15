import asyncio
import uuid
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from auth.enums import TwitchSubscriptionStatus
from auth.event import (
    TwitchSubscriptionCancelRequestedEvent,
    TwitchSubscriptionRequestedEvent,
    parse_twitch_subscription_event,
)
from auth.model import PlatformToken, TwitchSubscription
from auth.service.twitch.eventsub import TwitchChatSubscription
from auth.service.twitch.subscription import TwitchSubscriptionService
from auth.service.twitch.subscription_consumer import TwitchSubscriptionConsumer
from core.db.session import get_db_session
from moderator.enums import ModeratorPlatform


class FakeKafkaConsumer:
    def __init__(self, results=None):
        self._results = list(results or [])
        self.commit_count = 0
        self.started = False
        self.stopped = False
        self.getmany_calls = []

    async def start(self):
        self.started = True

    async def stop(self):
        self.stopped = True

    async def commit(self):
        self.commit_count += 1

    async def getmany(self, timeout_ms, max_records):
        self.getmany_calls.append((timeout_ms, max_records))
        if not self._results:
            return {}
        return self._results.pop(0)


class FakeEventSubService:
    def __init__(self):
        self.ensure_conduit_calls = 0
        self.subscribed_tokens = []
        self.cancelled_ids = []
        self.active = 0
        self.max_active = 0
        self.both_started = asyncio.Event()
        self.wait_for_peer = False
        self.raise_for = set()

    async def ensure_conduit(self):
        self.ensure_conduit_calls += 1
        return "conduit-id"

    async def subscribe_chat_message(self, user_token):
        self.subscribed_tokens.append(user_token)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        if len(self.subscribed_tokens) >= 2:
            self.both_started.set()
        try:
            if self.wait_for_peer:
                await asyncio.wait_for(self.both_started.wait(), timeout=1)
            if user_token in self.raise_for:
                raise RuntimeError("twitch failed")
            return TwitchChatSubscription(
                broadcaster_user_id=f"broadcaster-{user_token}",
                subscription_id=f"subscription-{user_token}",
                created=True,
            )
        finally:
            self.active -= 1

    async def cancel_subscription(self, subscription_id):
        self.cancelled_ids.append(subscription_id)

    async def cancel_chat_message_subscription(self, *args, **kwargs):
        return False


def _message(event):
    return SimpleNamespace(value=event.model_dump_json().encode("utf-8"))


async def _create_token(user_id):
    async with get_db_session() as db_sess:
        token = PlatformToken(
            user_id=user_id,
            platform=ModeratorPlatform.TWITCH,
            token=f"user-token-{user_id}",
        )
        db_sess.add(token)
        await db_sess.flush()
        token_id = token.id
        await db_sess.commit()
        return token_id


@pytest.mark.asyncio(loop_scope="session")
async def test_success(create_user):
    user_id = create_user()
    token_id = await _create_token(user_id)
    event = TwitchSubscriptionRequestedEvent(platform_token_id=token_id)
    fake_kafka = FakeKafkaConsumer([{"partition": [_message(event)]}])
    fake_eventsub = FakeEventSubService()
    consumer = TwitchSubscriptionConsumer(
        kafka_consumer=fake_kafka,
        eventsub_service=fake_eventsub,
        batch_size=10,
        interval=0.5,
    )
    processed = await consumer.consume_once()
    assert processed == 1
    assert fake_kafka.commit_count == 1
    async with get_db_session() as db_sess:
        row = await db_sess.scalar(
            sa.select(TwitchSubscription).where(
                TwitchSubscription.platform_token_id == token_id
            )
        )
    assert row is not None
    assert row.status == TwitchSubscriptionStatus.COMPLETED
    assert row.subscription_id is not None
    assert row.broadcaster_user_id is not None
    assert row.completed_at is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_concurrent(create_user):
    user_id = create_user()
    token1 = await _create_token(user_id)
    token2 = await _create_token(user_id)
    events = [
        TwitchSubscriptionRequestedEvent(platform_token_id=token1),
        TwitchSubscriptionRequestedEvent(platform_token_id=token2),
    ]
    fake_kafka = FakeKafkaConsumer([{"partition": [_message(e) for e in events]}])
    fake_eventsub = FakeEventSubService()
    fake_eventsub.wait_for_peer = True
    consumer = TwitchSubscriptionConsumer(
        fake_kafka, fake_eventsub, batch_size=10, interval=0.5
    )
    processed = await consumer.consume_once()
    assert processed == 2
    assert fake_kafka.commit_count == 1
    assert fake_eventsub.max_active == 2


@pytest.mark.asyncio(loop_scope="session")
async def test_failed(create_user):
    user_id = create_user()
    token_id = await _create_token(user_id)
    token = None
    async with get_db_session() as db_sess:
        token = await db_sess.get(PlatformToken, token_id)
    event = TwitchSubscriptionRequestedEvent(platform_token_id=token_id)
    fake_kafka = FakeKafkaConsumer([{"partition": [_message(event)]}])
    fake_eventsub = FakeEventSubService()
    fake_eventsub.raise_for.add(token.token)
    consumer = TwitchSubscriptionConsumer(
        fake_kafka, fake_eventsub, batch_size=10, interval=0.5
    )
    await consumer.consume_once()
    async with get_db_session() as db_sess:
        row = await db_sess.scalar(
            sa.select(TwitchSubscription).where(
                TwitchSubscription.platform_token_id == token_id
            )
        )
    assert row.status == TwitchSubscriptionStatus.FAILED
    assert "twitch failed" in row.error


@pytest.mark.asyncio(loop_scope="session")
async def test_cancel(create_user):
    user_id = create_user()
    token_id = await _create_token(user_id)
    service = TwitchSubscriptionService()
    async with get_db_session() as db_sess:
        await service.mark_completed(
            token_id, "broadcaster-id", "subscription-id", db_sess
        )
        await db_sess.commit()
    event = TwitchSubscriptionCancelRequestedEvent(platform_token_id=token_id)
    fake_kafka = FakeKafkaConsumer([{"partition": [_message(event)]}])
    fake_eventsub = FakeEventSubService()
    consumer = TwitchSubscriptionConsumer(
        fake_kafka, fake_eventsub, batch_size=10, interval=0.5
    )
    await consumer.consume_once()
    assert fake_eventsub.cancelled_ids == ["subscription-id"]
    assert fake_kafka.commit_count == 1
    async with get_db_session() as db_sess:
        row = await db_sess.scalar(
            sa.select(TwitchSubscription).where(
                TwitchSubscription.platform_token_id == token_id
            )
        )
    assert row.status == TwitchSubscriptionStatus.CANCELLED
    assert row.cancelled_at is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_collect():
    messages = [SimpleNamespace(value=b"1"), SimpleNamespace(value=b"2")]
    fake_kafka = FakeKafkaConsumer([{"partition": messages}])
    consumer = TwitchSubscriptionConsumer(
        fake_kafka, FakeEventSubService(), batch_size=2, interval=10
    )
    batch = await consumer.collect_batch()
    assert len(batch) == 2
    assert len(fake_kafka.getmany_calls) == 1


@pytest.mark.asyncio(loop_scope="session")
async def test_start():
    order = []

    class RecordingEventSub(FakeEventSubService):
        async def ensure_conduit(self):
            order.append("conduit")
            return "conduit-id"

    class RecordingKafka(FakeKafkaConsumer):
        async def start(self):
            order.append("kafka")
            await super().start()

    fake_kafka = RecordingKafka()
    consumer = TwitchSubscriptionConsumer(
        fake_kafka, RecordingEventSub(), batch_size=1, interval=0.1
    )
    await consumer.start()
    assert order == ["conduit", "kafka"]
    assert fake_kafka.started is True


@pytest.mark.asyncio(loop_scope="session")
async def test_list_for_user_and_parse(create_user):
    user_id = create_user()
    other = create_user()
    async with get_db_session() as db_sess:
        token = PlatformToken(
            user_id=user_id, platform=ModeratorPlatform.TWITCH, token="user-token"
        )
        other_token = PlatformToken(
            user_id=other, platform=ModeratorPlatform.TWITCH, token="other-token"
        )
        db_sess.add_all([token, other_token])
        await db_sess.flush()
        service = TwitchSubscriptionService()
        await service.mark_pending(token.id, db_sess)
        await service.mark_completed(
            token.id, "broadcaster-id", "subscription-id", db_sess
        )
        await service.mark_pending(other_token.id, db_sess)
        await db_sess.commit()
        token_id = token.id
    async with get_db_session() as db_sess:
        subs = await TwitchSubscriptionService().list_for_user(user_id, db_sess)
    assert len(subs) == 1
    assert subs[0].platform_token_id == token_id
    assert subs[0].status == TwitchSubscriptionStatus.COMPLETED
    assert subs[0].subscription_id == "subscription-id"

    token_id = uuid.uuid4()
    requested = parse_twitch_subscription_event(
        TwitchSubscriptionRequestedEvent(platform_token_id=token_id).model_dump_json()
    )
    cancel = parse_twitch_subscription_event(
        TwitchSubscriptionCancelRequestedEvent(
            platform_token_id=token_id
        ).model_dump_json()
    )
    legacy = parse_twitch_subscription_event(
        '{"platform_token_id": "' + str(token_id) + '"}'
    )
    assert isinstance(requested, TwitchSubscriptionRequestedEvent)
    assert isinstance(cancel, TwitchSubscriptionCancelRequestedEvent)
    assert isinstance(legacy, TwitchSubscriptionRequestedEvent)
    assert legacy.platform_token_id == token_id
