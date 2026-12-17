import uuid

import pytest

from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from core.db.session import get_db_session
from moderator.action.discord import DiscordTimeoutAction
from moderator.enums import (
    ModeratorActionAuditEvent as AuditEvent,
    ModeratorActionStatus as Status,
    ModeratorPlatform,
)
from moderator.event import (
    DiscordActionRequestedEvent,
    TwitchActionRequestedEvent,
    parse_action_requested_event,
)
from moderator.exception import (
    ModeratorActionNotAwaitingApprovalException,
    ModeratorActionNotFoundException,
    ModeratorNotFoundException,
)
from moderator.service.audit import ModeratorActionAuditService

from .consumer_util import PERFORMED, FakeExecutor, make_consumer, outbox_payloads
from .util import (
    get_row,
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    make_twitch_event,
    persist_events,
    set_status,
)


async def _awaiting(moderator_service, user_id, platform=ModeratorPlatform.DISCORD):
    moderator = await make_platform_moderator(moderator_service, user_id, platform)
    make = make_twitch_event if platform == ModeratorPlatform.TWITCH else make_discord_event
    event = make(moderator.id, requires_approval=True)
    await persist_events(make_action_service(moderator_service), event)
    await set_status(event.action.id, Status.AWAITING_APPROVAL)
    return moderator, event


async def _approve(moderator_service, moderator_id, action_id, user_id):
    async with get_db_session() as db_sess:
        return await make_action_service(moderator_service).approve(
            moderator_id, action_id, user_id, db_sess
        )


async def _audit(action_id):
    async with get_db_session() as db_sess:
        logs = await ModeratorActionAuditService().list_for_action(action_id, db_sess)
    return [(log.event, log.requester) for log in logs]


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_audits_and_requests_execution_as_the_user(
    moderator_service, create_user
):
    user_id = create_user()
    action = DiscordTimeoutAction(user_id=7, duration=600)
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    pending = make_discord_event(moderator.id, action=action, requires_approval=True)
    await persist_events(make_action_service(moderator_service), pending)
    await set_status(action.id, Status.AWAITING_APPROVAL)

    approved = await _approve(moderator_service, moderator.id, action.id, user_id)

    assert approved.status == Status.APPROVED
    assert (await get_row(action.id)).status == Status.APPROVED
    assert await _audit(action.id) == [(AuditEvent.APPROVED, str(user_id))]
    [payload] = await outbox_payloads(action.id, KAFKA_MODERATOR_ACTIONS_TOPIC)
    event = parse_action_requested_event(payload)
    assert isinstance(event, DiscordActionRequestedEvent)
    assert event.requester == str(user_id)
    assert event.requires_approval is False
    assert event.moderator_id == moderator.id
    assert event.action == action
    assert event.execution_context() == pending.execution_context()


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_rebuilds_twitch_events_with_their_context(
    moderator_service, create_user
):
    user_id = create_user()
    moderator, pending = await _awaiting(
        moderator_service, user_id, ModeratorPlatform.TWITCH
    )

    await _approve(moderator_service, moderator.id, pending.action.id, user_id)

    [payload] = await outbox_payloads(pending.action.id, KAFKA_MODERATOR_ACTIONS_TOPIC)
    event = parse_action_requested_event(payload)
    assert isinstance(event, TwitchActionRequestedEvent)
    assert event.action == pending.action
    assert event.execution_context() == pending.execution_context()


@pytest.mark.asyncio(loop_scope="session")
async def test_approved_action_is_executed_by_the_consumer(
    moderator_service, create_user
):
    user_id = create_user()
    moderator, pending = await _awaiting(moderator_service, user_id)
    executor = FakeExecutor(PERFORMED)
    await _approve(moderator_service, moderator.id, pending.action.id, user_id)
    [payload] = await outbox_payloads(pending.action.id, KAFKA_MODERATOR_ACTIONS_TOPIC)

    await make_consumer(moderator_service, executor).process_events(
        [parse_action_requested_event(payload)]
    )

    assert len(executor.calls) == 1
    assert (await get_row(pending.action.id)).status == Status.COMPLETE
    assert await _audit(pending.action.id) == [
        (AuditEvent.APPROVED, str(user_id)),
        (AuditEvent.PERFORMED, str(user_id)),
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_approval_state_and_event_roll_back_together(
    moderator_service, create_user
):
    user_id = create_user()
    moderator, pending = await _awaiting(moderator_service, user_id)

    with pytest.raises(RuntimeError):
        async with get_db_session() as db_sess:
            await make_action_service(moderator_service).approve(
                moderator.id, pending.action.id, user_id, db_sess
            )
            raise RuntimeError("request failed before commit")

    assert (await get_row(pending.action.id)).status == Status.AWAITING_APPROVAL
    assert await outbox_payloads(pending.action.id, KAFKA_MODERATOR_ACTIONS_TOPIC) == []
    assert await _audit(pending.action.id) == []


@pytest.mark.parametrize(
    "status",
    [Status.PENDING, Status.APPROVED, Status.REJECTED, Status.COMPLETE, Status.FAILED],
)
@pytest.mark.asyncio(loop_scope="session")
async def test_approve_requires_an_action_awaiting_approval(
    moderator_service, create_user, status
):
    user_id = create_user()
    moderator, pending = await _awaiting(moderator_service, user_id)
    await set_status(pending.action.id, status)

    with pytest.raises(ModeratorActionNotAwaitingApprovalException):
        await _approve(moderator_service, moderator.id, pending.action.id, user_id)

    assert (await get_row(pending.action.id)).status == status
    assert await outbox_payloads(pending.action.id, KAFKA_MODERATOR_ACTIONS_TOPIC) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_raises_for_unknown_action(moderator_service, create_user):
    user_id = create_user()
    moderator, _ = await _awaiting(moderator_service, user_id)

    with pytest.raises(ModeratorActionNotFoundException):
        await _approve(moderator_service, moderator.id, uuid.uuid4(), user_id)


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_raises_for_moderator_of_another_user(
    moderator_service, create_user
):
    moderator, pending = await _awaiting(moderator_service, create_user())

    with pytest.raises(ModeratorNotFoundException):
        await _approve(moderator_service, moderator.id, pending.action.id, create_user())

    assert (await get_row(pending.action.id)).status == Status.AWAITING_APPROVAL
