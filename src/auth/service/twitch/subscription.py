import uuid

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from auth.enums import TwitchSubscriptionStatus
from auth.model import PlatformToken, TwitchSubscription
from auth.schema import TwitchSubscriptionResponse
from auth.service.twitch.eventsub import TWITCH_CHAT_MESSAGE_EVENT_TYPE
from lib.util import get_datetime


class TwitchSubscriptionService:
    """Persists the status of conduit-backed EventSub subscriptions."""

    async def mark_pending(
        self,
        platform_token_id: uuid.UUID,
        db_sess: AsyncSession,
        event_type: str = TWITCH_CHAT_MESSAGE_EVENT_TYPE,
    ) -> TwitchSubscription:
        now = get_datetime()
        stmt = (
            pg_insert(TwitchSubscription)
            .values(
                id=uuid.uuid4(),
                platform_token_id=platform_token_id,
                event_type=event_type,
                status=TwitchSubscriptionStatus.PENDING,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_twitch_subscriptions_platform_token_id_event_type",
                set_={
                    "status": TwitchSubscriptionStatus.PENDING,
                    "error": None,
                    "completed_at": None,
                    "cancelled_at": None,
                    "updated_at": now,
                },
            )
            .returning(TwitchSubscription.id)
        )
        row_id = await db_sess.scalar(stmt)
        subscription = await db_sess.get(TwitchSubscription, row_id)
        if subscription is not None:
            await db_sess.refresh(subscription)
        return subscription

    async def mark_completed(
        self,
        platform_token_id: uuid.UUID,
        broadcaster_user_id: str | None,
        subscription_id: str | None,
        db_sess: AsyncSession,
        event_type: str = TWITCH_CHAT_MESSAGE_EVENT_TYPE,
    ) -> TwitchSubscription:
        subscription = await self._get_or_create(
            platform_token_id, event_type, db_sess
        )
        now = get_datetime()
        subscription.broadcaster_user_id = broadcaster_user_id
        subscription.subscription_id = subscription_id
        subscription.status = TwitchSubscriptionStatus.COMPLETED
        subscription.error = None
        subscription.completed_at = now
        subscription.cancelled_at = None
        subscription.updated_at = now
        await db_sess.flush()
        await db_sess.refresh(subscription)
        return subscription

    async def mark_failed(
        self,
        platform_token_id: uuid.UUID,
        error: str | Exception,
        db_sess: AsyncSession,
        event_type: str = TWITCH_CHAT_MESSAGE_EVENT_TYPE,
        broadcaster_user_id: str | None = None,
    ) -> TwitchSubscription:
        subscription = await self._get_or_create(
            platform_token_id, event_type, db_sess
        )
        now = get_datetime()
        if broadcaster_user_id is not None:
            subscription.broadcaster_user_id = broadcaster_user_id
        subscription.status = TwitchSubscriptionStatus.FAILED
        subscription.error = str(error)
        subscription.completed_at = now
        subscription.updated_at = now
        await db_sess.flush()
        await db_sess.refresh(subscription)
        return subscription

    async def mark_cancelled(
        self,
        platform_token_id: uuid.UUID,
        db_sess: AsyncSession,
        event_type: str = TWITCH_CHAT_MESSAGE_EVENT_TYPE,
        broadcaster_user_id: str | None = None,
        create: bool = True,
    ) -> list[TwitchSubscription] | TwitchSubscription | None:
        result = await db_sess.execute(
            sa.select(TwitchSubscription).where(
                TwitchSubscription.platform_token_id == platform_token_id,
                TwitchSubscription.event_type == event_type,
            )
        )
        rows = list(result.scalars().all())
        now = get_datetime()
        if not rows and create:
            subscription = TwitchSubscription(
                id=uuid.uuid4(),
                platform_token_id=platform_token_id,
                event_type=event_type or TWITCH_CHAT_MESSAGE_EVENT_TYPE,
                status=TwitchSubscriptionStatus.CANCELLED,
                broadcaster_user_id=broadcaster_user_id,
                cancelled_at=now,
                created_at=now,
                updated_at=now,
            )
            db_sess.add(subscription)
            await db_sess.flush()
            await db_sess.refresh(subscription)
            return subscription

        for subscription in rows:
            subscription.status = TwitchSubscriptionStatus.CANCELLED
            subscription.error = None
            subscription.cancelled_at = now
            subscription.updated_at = now
            await db_sess.flush()
            await db_sess.refresh(subscription)
        return rows

    async def get_by_platform_token(
        self,
        platform_token_id: uuid.UUID,
        db_sess: AsyncSession,
        event_type: str = TWITCH_CHAT_MESSAGE_EVENT_TYPE,
    ) -> TwitchSubscription | None:
        return await db_sess.scalar(
            sa.select(TwitchSubscription).where(
                TwitchSubscription.platform_token_id == platform_token_id,
                TwitchSubscription.event_type == event_type,
            )
        )

    async def list_by_platform_token(
        self,
        platform_token_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> list[TwitchSubscriptionResponse]:
        result = await db_sess.execute(
            sa.select(TwitchSubscription)
            .where(TwitchSubscription.platform_token_id == platform_token_id)
            .order_by(TwitchSubscription.created_at)
        )
        return [
            TwitchSubscriptionResponse.from_model(subscription)
            for subscription in result.scalars().all()
        ]

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> list[TwitchSubscriptionResponse]:
        result = await db_sess.execute(
            sa.select(TwitchSubscription)
            .join(
                PlatformToken,
                PlatformToken.id == TwitchSubscription.platform_token_id,
            )
            .where(PlatformToken.user_id == user_id)
            .order_by(TwitchSubscription.created_at)
        )
        return [
            TwitchSubscriptionResponse.from_model(subscription)
            for subscription in result.scalars().all()
        ]

    async def _get_or_create(
        self,
        platform_token_id: uuid.UUID,
        event_type: str,
        db_sess: AsyncSession,
    ) -> TwitchSubscription:
        subscription = await db_sess.scalar(
            sa.select(TwitchSubscription)
            .where(
                TwitchSubscription.platform_token_id == platform_token_id,
                TwitchSubscription.event_type == event_type,
            )
            .with_for_update()
        )
        if subscription is None:
            now = get_datetime()
            subscription = TwitchSubscription(
                id=uuid.uuid4(),
                platform_token_id=platform_token_id,
                event_type=event_type,
                status=TwitchSubscriptionStatus.PENDING,
                created_at=now,
                updated_at=now,
            )
            db_sess.add(subscription)
        return subscription
