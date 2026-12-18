import uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from config import KAFKA_MODERATOR_EVENTS_TOPIC
from event.publisher import EventPublisher
from moderator.enums import ModeratorPlatform
from moderator.event import (
    ModeratorEvent,
    ModeratorPingEvent,
    ModeratorPolicyUpdatedEvent,
    ModeratorStartEvent,
    ModeratorStopEvent,
)
from moderator.exception import (
    ModeratorAlreadyExistsException,
    ModeratorNotFoundException,
)
from moderator.model import Moderator
from moderator.schema import (
    ModeratorCreate,
    ModeratorPolicyUpdate,
    ModeratorResponse,
    ModeratorUpdate,
)


class ModeratorService:
    def __init__(self, event_publisher: EventPublisher):
        self._event_publisher = event_publisher

    async def start(
        self, id: uuid.UUID, user_id: uuid.UUID, db_sess: AsyncSession
    ) -> None:
        await self._publish_control_event(
            ModeratorStartEvent(moderator_id=id), id, user_id, db_sess
        )

    async def stop(
        self, id: uuid.UUID, user_id: uuid.UUID, db_sess: AsyncSession
    ) -> None:
        await self._publish_control_event(
            ModeratorStopEvent(moderator_id=id), id, user_id, db_sess
        )

    async def ping(
        self, id: uuid.UUID, user_id: uuid.UUID, db_sess: AsyncSession
    ) -> None:
        await self._publish_control_event(
            ModeratorPingEvent(moderator_id=id), id, user_id, db_sess
        )

    async def _publish_control_event(
        self,
        event: ModeratorEvent,
        id: uuid.UUID,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> None:
        await self.get(id, user_id, db_sess)
        await self._event_publisher.publish(
            event, KAFKA_MODERATOR_EVENTS_TOPIC, db_sess
        )

    async def create(
        self,
        request: ModeratorCreate,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
    ) -> ModeratorResponse:
        existing = await db_sess.scalar(
            sa.select(Moderator.id).where(
                Moderator.platform == request.platform,
                Moderator.platform_community_id == request.platform_community_id,
            )
        )
        if existing is not None:
            raise ModeratorAlreadyExistsException()

        moderator = Moderator(
            user_id=user_id,
            platform=request.platform,
            platform_community_id=request.platform_community_id,
            community_policy=request.community_policy,
            name=request.name,
            action_config=request.action_config,
        )
        db_sess.add(moderator)
        await db_sess.flush()
        await db_sess.refresh(moderator)
        return ModeratorResponse.from_model(moderator)

    async def get(
        self, id: uuid.UUID, user_id: uuid.UUID, db_sess: AsyncSession
    ) -> ModeratorResponse:
        moderator = await db_sess.scalar(
            sa.select(Moderator).where(
                Moderator.id == id,
                Moderator.user_id == user_id,
            )
        )
        if moderator is None:
            raise ModeratorNotFoundException()
        return ModeratorResponse.from_model(moderator)

    async def get_by_id(
        self, id: uuid.UUID, db_sess: AsyncSession, lock: bool = True
    ) -> ModeratorResponse:
        moderator = await db_sess.get(Moderator, id, with_for_update=lock)
        if moderator is None:
            raise ModeratorNotFoundException()
        return ModeratorResponse.from_model(moderator)

    async def get_by_platform_community(
        self,
        platform: ModeratorPlatform,
        platform_community_id: str,
        db_sess: AsyncSession,
    ) -> ModeratorResponse:
        moderator = await db_sess.scalar(
            sa.select(Moderator).where(
                Moderator.platform == platform,
                Moderator.platform_community_id == platform_community_id,
            )
        )
        if moderator is None:
            raise ModeratorNotFoundException()
        return ModeratorResponse.from_model(moderator)

    async def list_by_platform_communities(
        self,
        platform_communities: list[tuple[ModeratorPlatform, str]],
        db_sess: AsyncSession,
    ) -> list[ModeratorResponse]:
        keys = list(dict.fromkeys(platform_communities))
        if not keys:
            return []

        result = await db_sess.execute(
            sa.select(Moderator).where(
                sa.or_(
                    *(
                        sa.and_(
                            Moderator.platform == platform,
                            Moderator.platform_community_id == platform_community_id,
                        )
                        for platform, platform_community_id in keys
                    )
                )
            )
        )
        return [
            ModeratorResponse.from_model(moderator)
            for moderator in result.scalars().all()
        ]

    async def list(
        self,
        user_id: uuid.UUID,
        db_sess: AsyncSession,
        *,
        platform: ModeratorPlatform | None = None,
        platform_community_id: str | None = None,
        page: int = 1,
        limit: int = 50,
    ) -> tuple[list[ModeratorResponse], bool]:
        stmt = (
            sa.select(Moderator)
            .where(Moderator.user_id == user_id)
            .order_by(Moderator.created_at.desc())
        )
        if platform is not None:
            stmt = stmt.where(Moderator.platform == platform)
        if platform_community_id is not None:
            stmt = stmt.where(Moderator.platform_community_id == platform_community_id)

        result = await db_sess.execute(stmt.offset((page - 1) * limit).limit(limit + 1))
        moderators = list(result.scalars().all())
        has_next = len(moderators) > limit
        return [
            ModeratorResponse.from_model(moderator) for moderator in moderators[:limit]
        ], has_next

    # TODO: Emit update event to be consumed by moderator runtime for action config
    # changes to effect
    async def update(
        self,
        id: uuid.UUID,
        user_id: uuid.UUID,
        request: ModeratorUpdate,
        db_sess: AsyncSession,
    ) -> ModeratorResponse:
        moderator = await db_sess.scalar(
            sa.select(Moderator).where(
                Moderator.id == id,
                Moderator.user_id == user_id,
            )
        )
        if moderator is None:
            raise ModeratorNotFoundException()

        if request.name is not None:
            moderator.name = request.name
        if request.action_config is not None:
            moderator.action_config = request.action_config

        await db_sess.flush()
        await db_sess.refresh(moderator)
        return ModeratorResponse.from_model(moderator)

    async def update_policy(
        self,
        id: uuid.UUID,
        user_id: uuid.UUID,
        request: ModeratorPolicyUpdate,
        db_sess: AsyncSession,
    ) -> ModeratorResponse:
        moderator = await db_sess.scalar(
            sa.select(Moderator).where(
                Moderator.id == id,
                Moderator.user_id == user_id,
            )
        )
        if moderator is None:
            raise ModeratorNotFoundException()

        moderator.community_policy = request.community_policy
        await db_sess.flush()
        await db_sess.refresh(moderator)

        await self._event_publisher.publish(
            ModeratorPolicyUpdatedEvent(moderator_id=moderator.id),
            KAFKA_MODERATOR_EVENTS_TOPIC,
            db_sess,
        )
        return ModeratorResponse.from_model(moderator)

    # TODO: Emit a delete event to be consumed by moderator runtime to remove it 
    # from the registry. Removing unncessary processing
    async def delete(
        self, id: uuid.UUID, user_id: uuid.UUID, db_sess: AsyncSession
    ) -> None:
        moderator = await db_sess.scalar(
            sa.select(Moderator).where(
                Moderator.id == id,
                Moderator.user_id == user_id,
            )
        )
        if moderator is None:
            raise ModeratorNotFoundException()
        await db_sess.delete(moderator)
