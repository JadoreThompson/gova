import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from auth.event import (
    TwitchSubscriptionCancelRequestedEvent,
    TwitchSubscriptionRequestedEvent,
    parse_twitch_subscription_event,
)
from auth.model import PlatformToken, TwitchSubscription
from auth.service.twitch.eventsub import TwitchEventSubService
from auth.service.twitch.subscription import TwitchSubscriptionService
from config import (
    TWITCH_SUBSCRIPTION_BATCH_INTERVAL,
    TWITCH_SUBSCRIPTION_BATCH_SIZE,
)
from core.db.session import get_db_session

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _CancelTarget:
    event_type: str
    subscription_id: str | None
    broadcaster_user_id: str | None


class TwitchSubscriptionConsumer:
    """Consumes Twitch subscription events and applies them to Twitch + DB."""

    def __init__(
        self,
        kafka_consumer,
        eventsub_service: TwitchEventSubService,
        subscription_service: TwitchSubscriptionService | None = None,
        *,
        batch_size: int = TWITCH_SUBSCRIPTION_BATCH_SIZE,
        interval: float = TWITCH_SUBSCRIPTION_BATCH_INTERVAL,
        session_factory: Callable[
            [], AbstractAsyncContextManager[AsyncSession]
        ] = get_db_session,
    ) -> None:
        if batch_size < 1:
            raise ValueError("batch_size must be greater than zero")
        if interval <= 0:
            raise ValueError("interval must be greater than zero")

        self._kafka_consumer = kafka_consumer
        self._eventsub_service = eventsub_service
        self._subscription_service = (
            subscription_service or TwitchSubscriptionService()
        )
        self._batch_size = batch_size
        self._interval = interval
        self._session_factory = session_factory

    @property
    def batch_size(self) -> int:
        return self._batch_size

    @property
    def interval(self) -> float:
        return self._interval

    async def start(self) -> None:
        await self._eventsub_service.ensure_conduit()
        await self._kafka_consumer.start()

    async def stop(self) -> None:
        await self._kafka_consumer.stop()

    async def run(self) -> None:
        await self.start()
        try:
            while True:
                processed = await self.consume_once()
                if processed == 0:
                    await asyncio.sleep(self._interval)
        finally:
            await self.stop()

    async def collect_batch(self) -> list:
        batch: list = []
        deadline = time.monotonic() + self._interval
        while len(batch) < self._batch_size:
            remaining = deadline - time.monotonic()
            timeout_ms = max(0, int(remaining * 1000))
            result = await self._kafka_consumer.getmany(
                timeout_ms=timeout_ms,
                max_records=self._batch_size - len(batch),
            )
            for records in result.values():
                batch.extend(records)
            if len(batch) >= self._batch_size:
                break
            if not result:
                break
            if time.monotonic() >= deadline:
                break
        return batch[: self._batch_size]

    async def consume_once(self) -> int:
        messages = await self.collect_batch()
        if not messages:
            return 0
        await self.process_batch(messages)
        await self._kafka_consumer.commit()
        return len(messages)

    async def process_batch(self, messages: list) -> None:
        results = await asyncio.gather(
            *(self.handle_message(message) for message in messages),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                logger.error(
                    "Failed to process Twitch subscription event: %s", result
                )

    async def handle_message(self, message) -> None:
        value = getattr(message, "value", None)
        if not value:
            logger.warning("Ignoring empty Twitch subscription event")
            return
        try:
            event = parse_twitch_subscription_event(value)
        except (UnicodeDecodeError, ValueError):
            logger.warning("Ignoring invalid Twitch subscription event")
            return

        try:
            if isinstance(event, TwitchSubscriptionCancelRequestedEvent):
                await self._handle_cancel(event.platform_token_id)
            elif isinstance(event, TwitchSubscriptionRequestedEvent):
                await self._handle_request(event.platform_token_id)
        except Exception:
            logger.exception("Failed to handle Twitch subscription event")

    async def _handle_request(self, platform_token_id: uuid.UUID) -> None:
        async with self._session_factory() as db_sess:
            token = await db_sess.get(PlatformToken, platform_token_id)
            if token is None:
                logger.warning(
                    "No platform token '%s' exists; skipping subscription",
                    platform_token_id,
                )
                return
            await self._subscription_service.mark_pending(
                platform_token_id, db_sess
            )
            await db_sess.commit()
            user_token = token.token

        try:
            result = await self._eventsub_service.subscribe_chat_message(
                user_token
            )
        except Exception as exc:
            logger.exception(
                "Failed to create Twitch subscription for platform token '%s'",
                platform_token_id,
            )
            async with self._session_factory() as db_sess:
                await self._subscription_service.mark_failed(
                    platform_token_id, str(exc), db_sess
                )
                await db_sess.commit()
            return

        async with self._session_factory() as db_sess:
            await self._subscription_service.mark_completed(
                platform_token_id,
                result.broadcaster_user_id,
                result.subscription_id,
                db_sess,
            )
            await db_sess.commit()

    async def _handle_cancel(self, platform_token_id: uuid.UUID) -> None:
        async with self._session_factory() as db_sess:
            token = await db_sess.get(PlatformToken, platform_token_id)
            if token is None:
                logger.warning(
                    "No platform token '%s' exists; skipping subscription cancel",
                    platform_token_id,
                )
                return

            rows = (
                await db_sess.execute(
                    sa.select(TwitchSubscription).where(
                        TwitchSubscription.platform_token_id == platform_token_id
                    )
                )
            ).scalars().all()
            targets = [
                _CancelTarget(
                    event_type=row.event_type,
                    subscription_id=row.subscription_id,
                    broadcaster_user_id=row.broadcaster_user_id,
                )
                for row in rows
            ]
            user_token = token.token

        if not targets:
            await self._cancel_missing_row(platform_token_id, user_token)
            return

        results = await asyncio.gather(
            *(
                self._cancel_target(platform_token_id, target, user_token)
                for target in targets
            ),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                logger.error(
                    "Failed to cancel Twitch subscription for platform token '%s': %s",
                    platform_token_id,
                    result,
                )

    async def _cancel_missing_row(
        self, platform_token_id: uuid.UUID, user_token: str
    ) -> None:
        try:
            await self._eventsub_service.cancel_chat_message_subscription(
                None, user_token
            )
        except Exception as exc:
            logger.exception(
                "Failed to cancel Twitch subscription for platform token '%s'",
                platform_token_id,
            )
            async with self._session_factory() as db_sess:
                await self._subscription_service.mark_failed(
                    platform_token_id, str(exc), db_sess
                )
                await db_sess.commit()
            return

        async with self._session_factory() as db_sess:
            await self._subscription_service.mark_cancelled(
                platform_token_id, db_sess, create=True
            )
            await db_sess.commit()

    async def _cancel_target(
        self,
        platform_token_id: uuid.UUID,
        target: _CancelTarget,
        user_token: str,
    ) -> None:
        try:
            if target.subscription_id:
                await self._eventsub_service.cancel_subscription(
                    target.subscription_id
                )
            else:
                await self._eventsub_service.cancel_chat_message_subscription(
                    None, user_token, target.broadcaster_user_id
                )
        except Exception as exc:
            logger.exception(
                "Failed to cancel Twitch subscription '%s' for platform token '%s'",
                target.subscription_id,
                platform_token_id,
            )
            async with self._session_factory() as db_sess:
                await self._subscription_service.mark_failed(
                    platform_token_id,
                    str(exc),
                    db_sess,
                    event_type=target.event_type,
                    broadcaster_user_id=target.broadcaster_user_id,
                )
                await db_sess.commit()
            return

        async with self._session_factory() as db_sess:
            await self._subscription_service.mark_cancelled(
                platform_token_id,
                db_sess,
                event_type=target.event_type,
                broadcaster_user_id=target.broadcaster_user_id,
                create=False,
            )
            await db_sess.commit()
