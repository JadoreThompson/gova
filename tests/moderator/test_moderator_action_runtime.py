import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from event.publisher import EventPublisher
from moderator.action.discord import DiscordReplyAction
from moderator.action.enums import ActionStatus
from moderator.action.setting import parse_action_configs, requires_approval
from moderator.adapter.base import PlatformAdapter
from moderator.enums import ModeratorPlatform
from moderator.event import ModeratorActionEvent, ModeratorActionProposal
from moderator.registry import ModeratorRegistry
from moderator.service.consumer import ChannelMessageConsumer
from moderator.service.moderator import ModeratorService


def _make_consumer() -> tuple[ChannelMessageConsumer, AsyncMock]:
    publisher = AsyncMock(spec=EventPublisher)
    consumer = ChannelMessageConsumer(
        registry=ModeratorRegistry(),
        discord_adapter=AsyncMock(spec=PlatformAdapter),
        twitch_adapter=AsyncMock(spec=PlatformAdapter),
        kafka_consumer=AsyncMock(),
        moderator_service=AsyncMock(spec=ModeratorService),
        event_publisher=publisher,
    )
    return consumer, publisher


def test_requires_approval_is_safe_by_default():
    assert requires_approval("reply", None) is True
    assert requires_approval("reply", {}) is True
    assert requires_approval("reply", parse_action_configs({"reply": {}})) is True


def test_requires_approval_respects_explicit_false():
    configs = parse_action_configs({"reply": {"requires_approval": False}})
    assert requires_approval("reply", configs) is False
    assert requires_approval("timeout", configs) is True


@pytest.mark.asyncio(loop_scope="session")
async def test_channel_consumer_emits_action_event_with_approval_status():
    consumer, publisher = _make_consumer()
    moderator_id = uuid.uuid4()
    moderator = SimpleNamespace(
        id=moderator_id,
        platform=ModeratorPlatform.DISCORD,
        platform_community_id="guild-1",
    )
    action = DiscordReplyAction(content="Please follow the rules.", reply_to=42)
    proposal = ModeratorActionProposal(
        platform=ModeratorPlatform.DISCORD,
        action=action,
        message_id=42,
        platform_user_id="author-1",
        context={"guild_id": "1", "channel_id": "2"},
        reason="Rule violation",
        requires_approval=True,
    )

    await consumer.execute_action(proposal, moderator)

    event, topic, _db_sess = publisher.publish.await_args.args
    assert isinstance(event, ModeratorActionEvent)
    assert event.moderator_id == moderator_id
    assert event.action_id is not None
    assert event.action == action
    assert event.message_id == 42
    assert event.platform_user_id == "author-1"
    assert event.reason == "Rule violation"
    assert event.context == {"guild_id": "1", "channel_id": "2"}
    assert event.requires_approval is True
    assert event.status == ActionStatus.AWAITING_APPROVAL
    assert topic == KAFKA_MODERATOR_ACTIONS_TOPIC


@pytest.mark.asyncio(loop_scope="session")
async def test_channel_consumer_emits_approved_status_for_auto_actions():
    consumer, publisher = _make_consumer()
    moderator_id = uuid.uuid4()
    moderator = SimpleNamespace(
        id=moderator_id,
        platform=ModeratorPlatform.DISCORD,
        platform_community_id="guild-1",
    )
    action = DiscordReplyAction(content="Auto reply.", reply_to=42)
    proposal = ModeratorActionProposal(
        platform=ModeratorPlatform.DISCORD,
        action=action,
        message_id=42,
        platform_user_id="author-1",
        requires_approval=False,
    )

    await consumer.execute_action(proposal, moderator)

    event = publisher.publish.await_args.args[0]
    assert event.status == ActionStatus.APPROVED
    assert event.requires_approval is False
