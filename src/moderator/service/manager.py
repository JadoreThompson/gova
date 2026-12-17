import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from config import KAFKA_MODERATOR_EVENTS_TOPIC
from event.publisher import EventPublisher
from moderator.action.setting import parse_action_configs
from moderator.service.base import BaseModeratorService
from moderator.conversation.manager import ConversationManager
from moderator.enums import ModeratorPlatform
from moderator.event import ModeratorStartedEvent
from moderator.registry import ModeratorRegistry
from moderator.schema import ModeratorResponse
from moderator.service.discord import DiscordModeratorService
from moderator.service.moderator import ModeratorService


class ModeratorManagerService:
    def __init__(
        self,
        moderator_service: ModeratorService,
        registry: ModeratorRegistry,
        event_publisher: EventPublisher,
    ) -> None:
        self._moderator_service = moderator_service
        self._registry = registry
        self._event_publisher = event_publisher

    async def create(
        self, moderator_id: uuid.UUID, db_sess: AsyncSession
    ) -> BaseModeratorService:
        """
        Constructs the moderator instance for the given id and publishes a
        started event.
        """
        moderator = await self._moderator_service.get_by_id(moderator_id, db_sess)

        mod = self._create_moderator(moderator)
        self._registry.add(mod)

        await self._event_publisher.publish(
            ModeratorStartedEvent(moderator_id=moderator.id),
            KAFKA_MODERATOR_EVENTS_TOPIC,
            db_sess,
        )

        return mod

    async def create_discord(
        self, guild_id: int, db_sess: AsyncSession
    ) -> DiscordModeratorService:
        """
        Creates moderator instance
        """
        moderator = await self._moderator_service.get_by_platform_community(
            ModeratorPlatform.DISCORD, str(guild_id), db_sess
        )
        mod = self._create_discord_moderator(moderator)
        self._registry.add(mod)

        await self._event_publisher.publish(
            ModeratorStartedEvent(moderator_id=moderator.id),
            KAFKA_MODERATOR_EVENTS_TOPIC,
            db_sess,
        )

        return mod

    def _create_moderator(
        self, moderator: ModeratorResponse
    ) -> BaseModeratorService:
        if moderator.platform == ModeratorPlatform.DISCORD:
            return self._create_discord_moderator(moderator)
        raise ValueError(f"Unsupported platform: {moderator.platform}")

    def _create_discord_moderator(
        self, moderator: ModeratorResponse
    ) -> DiscordModeratorService:
        return DiscordModeratorService(
            id=moderator.id,
            conversation_manager=ConversationManager(),
            guild_id=int(moderator.platform_community_id),
            policy=moderator.community_policy,
            event_publisher=self._event_publisher,
            action_configs=parse_action_configs(
                getattr(moderator, "action_config", None)
            ),
        )

    async def destroy(
        self,
        platform: ModeratorPlatform,
        platform_community_id: str,
    ) -> None:
        moderator = self._registry.get_by_platform_community(
            platform, platform_community_id
        )
        self._registry.remove(moderator.id)
