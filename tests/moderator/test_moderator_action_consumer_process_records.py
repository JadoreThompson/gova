import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import sqlalchemy as sa

from core.db.session import get_db_session
from event.publisher import EventPublisher
from moderator.action.consumer import ModeratorActionConsumer
from moderator.action.discord import DiscordReplyAction
from moderator.action.enums import ActionAuditEvent, ActionStatus
from moderator.action.execution import ActionExecutionError, ActionExecutionResult
from moderator.action.model import ModeratorAction, ModeratorActionAudit
from moderator.action.service import ModeratorActionService
from moderator.adapter.executor import PlatformActionExecutor
from moderator.enums import ModeratorPlatform
from tests.moderator.action_util import create_action
from tests.moderator.util import make_create


def _record(payload) -> SimpleNamespace:
    return SimpleNamespace(
        value=payload.model_dump_json().encode("utf-8"),
    )


def _make_consumer(
    action_service: ModeratorActionService,
    discord_adapter: AsyncMock,
    twitch_adapter: AsyncMock,
    **kwargs,
) -> ModeratorActionConsumer:
    return ModeratorActionConsumer(
        kafka_consumer=AsyncMock(),
        action_service=action_service,
        discord_executor=discord_adapter,
        twitch_executor=twitch_adapter,
        retry_backoff=0,
        **kwargs,
    )


def _make_action_event(
    moderator_id: uuid.UUID,
    *,
    status: ActionStatus,
    requires_approval: bool,
    action_id: uuid.UUID | None = None,
    message_id: str = "message-1",
    platform_user_id: str = "author-1",
):
    from moderator.event import ModeratorActionEvent

    return ModeratorActionEvent(
        action_id=action_id or uuid.uuid4(),
        moderator_id=moderator_id,
        platform=ModeratorPlatform.DISCORD,
        platform_community_id="guild-1",
        action=DiscordReplyAction(content="Please follow the rules.", reply_to=1),
        message_id=message_id,
        platform_user_id=platform_user_id,
        reason="Violation",
        context={"guild_id": "1", "channel_id": "2"},
        requires_approval=requires_approval,
        status=status,
    )


async def _make_moderator(moderator_service, create_user) -> uuid.UUID:
    user_id = create_user()
    async with get_db_session() as db_sess:
        moderator = await moderator_service.create(make_create(), user_id, db_sess)
        await db_sess.flush()
        return moderator.id


@pytest.mark.asyncio(loop_scope="session")
async def test_process_records_inserts_awaiting_action_without_executing(
    moderator_service, create_user
):
    moderator_id = await _make_moderator(moderator_service, create_user)
    event = _make_action_event(
        moderator_id,
        status=ActionStatus.AWAITING_APPROVAL,
        requires_approval=True,
    )
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))
    discord_adapter = AsyncMock(spec=PlatformActionExecutor)
    consumer = _make_consumer(service, discord_adapter, AsyncMock(spec=PlatformActionExecutor))

    await consumer.process_records([_record(event)])

    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, event.action_id)
        assert action is not None
        assert action.status == ActionStatus.AWAITING_APPROVAL.value
    discord_adapter.execute_action.assert_not_awaited()


@pytest.mark.asyncio(loop_scope="session")
async def test_process_records_auto_executes_approved_action(
    moderator_service, create_user
):
    moderator_id = await _make_moderator(moderator_service, create_user)
    event = _make_action_event(
        moderator_id,
        status=ActionStatus.APPROVED,
        requires_approval=False,
    )
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))
    discord_adapter = AsyncMock(spec=PlatformActionExecutor)
    discord_adapter.execute_action.return_value = ActionExecutionResult(
        performed=True, details={"reply_message_id": "5"}
    )
    consumer = _make_consumer(service, discord_adapter, AsyncMock(spec=PlatformActionExecutor))

    await consumer.process_records([_record(event)])

    discord_adapter.execute_action.assert_awaited_once()
    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, event.action_id)
        assert action.status == ActionStatus.COMPLETED.value
        assert action.executed_at is not None
        audits = list(
            (
                await db_sess.execute(
                    sa.select(ModeratorActionAudit)
                    .where(ModeratorActionAudit.action_id == event.action_id)
                    .order_by(ModeratorActionAudit.created_at)
                )
            )
            .scalars()
            .all()
        )
        events = [audit.event for audit in audits]
        assert ActionAuditEvent.PROPOSED.value in events
        assert ActionAuditEvent.EXECUTION_STARTED.value in events
        assert ActionAuditEvent.EXECUTED.value in events


@pytest.mark.asyncio(loop_scope="session")
async def test_process_records_executes_approved_action_on_request(
    moderator_service, create_user
):
    from moderator.event import ModeratorActionRequestEvent

    moderator_id = await _make_moderator(moderator_service, create_user)
    action_id = await create_action(
        moderator_id,
        status=ActionStatus.APPROVED,
        action_type="reply",
        action_params={"type": "reply", "content": "Rule reminder.", "reply_to": 1},
    )
    request = ModeratorActionRequestEvent(
        action_id=action_id,
        moderator_id=moderator_id,
        approved_by=uuid.uuid4(),
    )
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))
    discord_adapter = AsyncMock(spec=PlatformActionExecutor)
    discord_adapter.execute_action.return_value = ActionExecutionResult(performed=True)
    consumer = _make_consumer(service, discord_adapter, AsyncMock(spec=PlatformActionExecutor))

    await consumer.process_records([_record(request)])

    discord_adapter.execute_action.assert_awaited_once()
    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, action_id)
        assert action.status == ActionStatus.COMPLETED.value


@pytest.mark.asyncio(loop_scope="session")
async def test_process_records_retries_retryable_failure_three_times(
    moderator_service, create_user
):
    from moderator.event import ModeratorActionRequestEvent

    moderator_id = await _make_moderator(moderator_service, create_user)
    action_id = await create_action(
        moderator_id,
        status=ActionStatus.APPROVED,
        action_type="reply",
        action_params={"type": "reply", "content": "Rule reminder.", "reply_to": 1},
        message_id="message-1",
    )
    request = ModeratorActionRequestEvent(
        action_id=action_id, moderator_id=moderator_id
    )
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))
    discord_adapter = AsyncMock(spec=PlatformActionExecutor)
    discord_adapter.execute_action.side_effect = ActionExecutionError(
        "Discord server error", retryable=True
    )
    consumer = _make_consumer(
        service,
        discord_adapter,
        AsyncMock(spec=PlatformActionExecutor),
        max_attempts=3,
    )

    await consumer.process_records([_record(request)])

    assert discord_adapter.execute_action.await_count == 3
    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, action_id)
        assert action.status == ActionStatus.FAILED.value
        assert "Discord server error" in action.error_msg
        assert action.execution_attempts == 3


@pytest.mark.asyncio(loop_scope="session")
async def test_process_records_stops_early_for_non_retryable_failure(
    moderator_service, create_user
):
    from moderator.event import ModeratorActionRequestEvent

    moderator_id = await _make_moderator(moderator_service, create_user)
    action_id = await create_action(
        moderator_id,
        status=ActionStatus.APPROVED,
        action_type="reply",
    )
    request = ModeratorActionRequestEvent(
        action_id=action_id, moderator_id=moderator_id
    )
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))
    discord_adapter = AsyncMock(spec=PlatformActionExecutor)
    discord_adapter.execute_action.side_effect = ActionExecutionError(
        "Bot removed from guild", retryable=False
    )
    consumer = _make_consumer(service, discord_adapter, AsyncMock(spec=PlatformActionExecutor))

    await consumer.process_records([_record(request)])

    assert discord_adapter.execute_action.await_count == 1
    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, action_id)
        assert action.status == ActionStatus.FAILED.value


@pytest.mark.asyncio(loop_scope="session")
async def test_process_records_skips_platform_error_when_db_has_completed_duplicate(
    moderator_service, create_user
):
    from moderator.event import ModeratorActionRequestEvent

    moderator_id = await _make_moderator(moderator_service, create_user)
    await create_action(
        moderator_id,
        status=ActionStatus.COMPLETED,
        action_type="reply",
        message_id="message-1",
    )
    action_id = await create_action(
        moderator_id,
        status=ActionStatus.APPROVED,
        action_type="reply",
        message_id="message-1",
    )
    request = ModeratorActionRequestEvent(
        action_id=action_id, moderator_id=moderator_id
    )
    service = ModeratorActionService(AsyncMock(spec=EventPublisher))
    discord_adapter = AsyncMock(spec=PlatformActionExecutor)
    consumer = _make_consumer(service, discord_adapter, AsyncMock(spec=PlatformActionExecutor))

    await consumer.process_records([_record(request)])

    discord_adapter.execute_action.assert_not_awaited()
    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, action_id)
        assert action.status == ActionStatus.COMPLETED.value
        audits = list(
            (
                await db_sess.execute(
                    sa.select(ModeratorActionAudit).where(
                        ModeratorActionAudit.action_id == action_id,
                        ModeratorActionAudit.event == ActionAuditEvent.EXECUTED.value,
                    )
                )
            )
            .scalars()
            .all()
        )
        assert audits[0].data["already_performed"] is True
        assert audits[0].data["source"] == "db"
