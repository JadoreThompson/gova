import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from config import KAFKA_MODERATOR_EVENTS_TOPIC
from event.publisher import EventPublisher
from moderator.enums import ModeratorPlatform
from moderator.event import ModeratorStartedEvent
from moderator.registry import ModeratorRegistry
from moderator.service.discord import DiscordModeratorService
from moderator.service.manager import ModeratorManagerService
from moderator.service.moderator import ModeratorService


def create_manager():
    moderator_service = AsyncMock(spec=ModeratorService)
    event_publisher = AsyncMock(spec=EventPublisher)
    registry = ModeratorRegistry()
    manager = ModeratorManagerService(
        moderator_service=moderator_service,
        registry=registry,
        event_publisher=event_publisher,
    )
    return (
        manager,
        moderator_service,
        registry,
        event_publisher,
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_create_constructs_discord_moderator():
    moderator_id = uuid.uuid4()
    guild_id = int(uuid.uuid4().int % 10**18)
    moderator = SimpleNamespace(
        id=moderator_id,
        platform=ModeratorPlatform.DISCORD,
        platform_community_id=str(guild_id),
        community_policy="Be nice.",
    )
    db_sess = AsyncMock()

    (
        manager,
        moderator_service,
        registry,
        event_publisher,
    ) = create_manager()
    moderator_service.get_by_id.return_value = moderator

    mod = await manager.create(moderator_id, db_sess)

    moderator_service.get_by_id.assert_awaited_once_with(moderator_id, db_sess)
    assert isinstance(mod, DiscordModeratorService)
    assert mod.id == moderator_id
    assert mod.platform_community_id == str(guild_id)
    assert mod.get_policy() == "Be nice."
    assert registry.get(moderator_id) is mod
    event, topic, published_db_sess = event_publisher.publish.await_args.args
    assert isinstance(event, ModeratorStartedEvent)
    assert event.moderator_id == moderator_id
    assert topic == KAFKA_MODERATOR_EVENTS_TOPIC
    assert published_db_sess is db_sess


@pytest.mark.asyncio(loop_scope="session")
async def test_create_discord_finds_moderator_by_platform_community():
    moderator_id = uuid.uuid4()
    guild_id = int(uuid.uuid4().int % 10**18)
    moderator = SimpleNamespace(
        id=moderator_id,
        platform=ModeratorPlatform.DISCORD,
        platform_community_id=str(guild_id),
        community_policy="Be nice.",
    )
    db_sess = AsyncMock()

    (
        manager,
        moderator_service,
        registry,
        event_publisher,
    ) = create_manager()
    moderator_service.get_by_platform_community.return_value = moderator

    mod = await manager.create_discord(guild_id, db_sess)

    moderator_service.get_by_platform_community.assert_awaited_once_with(
        ModeratorPlatform.DISCORD, str(guild_id), db_sess
    )
    assert isinstance(mod, DiscordModeratorService)
    assert mod.platform_community_id == str(guild_id)
    assert registry.get(moderator_id) is mod
    event, topic, _ = event_publisher.publish.await_args.args
    assert isinstance(event, ModeratorStartedEvent)
    assert topic == KAFKA_MODERATOR_EVENTS_TOPIC


@pytest.mark.asyncio(loop_scope="session")
async def test_create_raises_for_unsupported_platform():
    moderator_id = uuid.uuid4()
    moderator = SimpleNamespace(
        id=moderator_id,
        platform=ModeratorPlatform.YOUTUBE,
        platform_community_id="youtube-channel",
        community_policy="Be nice.",
    )

    (
        manager,
        moderator_service,
        registry,
        event_publisher,
    ) = create_manager()
    moderator_service.get_by_id.return_value = moderator

    with pytest.raises(ValueError):
        await manager.create(moderator_id, AsyncMock())

    assert moderator_id not in registry
    event_publisher.publish.assert_not_awaited()
