import uuid
from unittest.mock import AsyncMock

import pytest

from core.db.session import get_db_session
from moderator.action.base import SYSTEM_REQUESTER
from moderator.action.discord import DiscordReplyAction
from moderator.enums import (
    ModeratorActionAuditEvent as AuditEvent,
    ModeratorActionStatus as Status,
    ModeratorPlatform,
)
from moderator.schema import ModeratorActionAuditLogCreate
from moderator.service.audit import ModeratorActionAuditService

from .consumer_util import (
    ALREADY_PERFORMED,
    DLQ_TOPIC,
    FAILED,
    PERFORMED,
    RETRY_TOPIC,
    FakeExecutor,
    make_consumer,
    outbox_topics,
)
from .util import (
    BROADCASTER_ID,
    CHANNEL_ID,
    GUILD_ID,
    MESSAGE_ID,
    TWITCH_MESSAGE_ID,
    get_row,
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    make_twitch_event,
    persist_events,
    set_status,
)


async def _discord_moderator(moderator_service, create_user):
    return await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.DISCORD
    )


async def _audit_log(action_id):
    async with get_db_session() as db_sess:
        logs = await ModeratorActionAuditService().list_for_action(action_id, db_sess)
    return [(log.event, log.requester, log.attempt) for log in logs]


@pytest.mark.asyncio(loop_scope="session")
async def test_executes_runtime_action_with_context_and_completes_it(
    moderator_service, create_user
):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor(PERFORMED)
    event = make_discord_event(moderator.id, action=DiscordReplyAction(content="hi"))

    await make_consumer(moderator_service, executor).process_events([event])

    [(action, args, kwargs)] = executor.calls
    assert action == event.action
    assert args == ()
    assert kwargs == {
        "guild_id": GUILD_ID,
        "channel_id": CHANNEL_ID,
        "message_id": MESSAGE_ID,
    }
    row = await get_row(event.action.id)
    assert row.status == Status.COMPLETE
    assert row.attempts == 1
    assert await _audit_log(event.action.id) == [
        (AuditEvent.PERFORMED, SYSTEM_REQUESTER, 1)
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_passes_twitch_context_to_the_twitch_executor(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.TWITCH
    )
    executor = FakeExecutor(PERFORMED)
    event = make_twitch_event(moderator.id)

    await make_consumer(
        moderator_service, executor, platform=ModeratorPlatform.TWITCH
    ).process_events([event])

    [(_, _, kwargs)] = executor.calls
    assert kwargs == {"broadcaster_id": BROADCASTER_ID, "message_id": TWITCH_MESSAGE_ID}
    assert (await get_row(event.action.id)).status == Status.COMPLETE


@pytest.mark.asyncio(loop_scope="session")
async def test_action_requiring_approval_awaits_approval_without_executing(
    moderator_service, create_user
):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor()
    event = make_discord_event(moderator.id, requires_approval=True)

    await make_consumer(moderator_service, executor).process_events([event])

    assert executor.calls == []
    row = await get_row(event.action.id)
    assert row.status == Status.AWAITING_APPROVAL
    assert row.attempts == 0
    assert await outbox_topics(event.action.id) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_executes_approved_action_and_audits_the_requesting_user(
    moderator_service, create_user
):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor(PERFORMED)
    requester = str(uuid.uuid4())
    pending = make_discord_event(moderator.id, requires_approval=True)
    await persist_events(make_action_service(moderator_service), pending)
    await set_status(pending.action.id, Status.APPROVED)
    approved = pending.model_copy(
        update={"requester": requester, "requires_approval": False}
    )

    await make_consumer(moderator_service, executor).process_events([approved])

    assert len(executor.calls) == 1
    assert (await get_row(pending.action.id)).status == Status.COMPLETE
    assert await _audit_log(pending.action.id) == [
        (AuditEvent.PERFORMED, requester, 1)
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_awaiting_action_is_not_executed_without_approval(
    moderator_service, create_user
):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor()
    event = make_discord_event(moderator.id, requires_approval=True)
    consumer = make_consumer(moderator_service, executor)
    await consumer.process_events([event])

    # Even an event that does not ask for approval cannot skip it.
    await consumer.process_events(
        [event.model_copy(update={"requires_approval": False})]
    )

    assert executor.calls == []
    assert (await get_row(event.action.id)).status == Status.AWAITING_APPROVAL


@pytest.mark.parametrize(
    "status", [Status.REJECTED, Status.COMPLETE, Status.FAILED]
)
@pytest.mark.asyncio(loop_scope="session")
async def test_never_executes_actions_in_a_final_state(
    moderator_service, create_user, status
):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor()
    event = make_discord_event(moderator.id)
    await persist_events(make_action_service(moderator_service), event)
    await set_status(event.action.id, status)

    await make_consumer(moderator_service, executor).process_events([event])

    assert executor.calls == []
    assert (await get_row(event.action.id)).status == status


@pytest.mark.asyncio(loop_scope="session")
async def test_audit_log_check_skips_execution_of_performed_actions(
    moderator_service, create_user
):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor()
    event = make_discord_event(moderator.id)
    await persist_events(make_action_service(moderator_service), event)
    async with get_db_session() as db_sess:
        await ModeratorActionAuditService().record(
            ModeratorActionAuditLogCreate(
                action_id=event.action.id,
                moderator_id=moderator.id,
                event=AuditEvent.PERFORMED,
                requester=SYSTEM_REQUESTER,
                attempt=1,
            ),
            db_sess,
        )

    await make_consumer(moderator_service, executor).process_events([event])

    assert executor.calls == []
    row = await get_row(event.action.id)
    assert row.status == Status.COMPLETE
    assert row.attempts == 0


@pytest.mark.asyncio(loop_scope="session")
async def test_redelivered_events_execute_only_once(moderator_service, create_user):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor(PERFORMED)
    event = make_discord_event(moderator.id)
    consumer = make_consumer(moderator_service, executor)

    # Duplicated within a batch, then redelivered in a later batch.
    await consumer.process_events([event, event])
    await consumer.process_events([event])

    assert len(executor.calls) == 1
    assert (await get_row(event.action.id)).status == Status.COMPLETE
    assert await _audit_log(event.action.id) == [
        (AuditEvent.PERFORMED, SYSTEM_REQUESTER, 1)
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_operation_done_by_previous_run_completes_the_action(
    moderator_service, create_user
):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor(ALREADY_PERFORMED)
    event = make_discord_event(moderator.id)

    await make_consumer(moderator_service, executor).process_events([event])

    assert len(executor.calls) == 1
    assert (await get_row(event.action.id)).status == Status.COMPLETE
    assert await _audit_log(event.action.id) == [
        (AuditEvent.ALREADY_PERFORMED, SYSTEM_REQUESTER, 1)
    ]


@pytest.mark.parametrize("failure", [FAILED, RuntimeError("platform down")])
@pytest.mark.asyncio(loop_scope="session")
async def test_failed_execution_is_routed_for_retry(
    moderator_service, create_user, failure
):
    moderator = await _discord_moderator(moderator_service, create_user)
    event = make_discord_event(moderator.id)

    await make_consumer(moderator_service, FakeExecutor(failure)).process_events(
        [event]
    )

    row = await get_row(event.action.id)
    assert row.status == Status.PENDING
    assert row.attempts == 1
    assert await outbox_topics(event.action.id) == [RETRY_TOPIC]
    assert await _audit_log(event.action.id) == [
        (AuditEvent.EXECUTION_FAILED, SYSTEM_REQUESTER, 1)
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_retry_succeeds_after_a_failure(moderator_service, create_user):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor(FAILED, PERFORMED)
    event = make_discord_event(moderator.id)
    consumer = make_consumer(moderator_service, executor)

    await consumer.process_events([event])
    await consumer.process_events([event])  # the retry event

    assert len(executor.calls) == 2
    row = await get_row(event.action.id)
    assert row.status == Status.COMPLETE
    assert row.attempts == 2
    assert [entry[0] for entry in await _audit_log(event.action.id)] == [
        AuditEvent.EXECUTION_FAILED,
        AuditEvent.PERFORMED,
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_action_fails_and_is_dead_lettered_after_three_attempts(
    moderator_service, create_user
):
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor(FAILED)
    event = make_discord_event(moderator.id)
    consumer = make_consumer(moderator_service, executor)

    for _ in range(4):
        await consumer.process_events([event])

    assert len(executor.calls) == 3
    row = await get_row(event.action.id)
    assert row.status == Status.FAILED
    assert row.attempts == 3
    assert await outbox_topics(event.action.id) == [
        RETRY_TOPIC,
        RETRY_TOPIC,
        DLQ_TOPIC,
    ]
    audit = await _audit_log(event.action.id)
    assert audit.count((AuditEvent.FAILED, SYSTEM_REQUESTER, 3)) == 1
    assert [entry for entry in audit if entry[0] == AuditEvent.EXECUTION_FAILED] == [
        (AuditEvent.EXECUTION_FAILED, SYSTEM_REQUESTER, attempt)
        for attempt in (1, 2, 3)
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_exhausted_attempts_without_a_result_are_dead_lettered(
    moderator_service, create_user
):
    # e.g. the consumer crashed after counting attempts but before persisting
    # their results.
    moderator = await _discord_moderator(moderator_service, create_user)
    executor = FakeExecutor()
    event = make_discord_event(moderator.id)
    action_service = make_action_service(moderator_service)
    await persist_events(action_service, event)
    for _ in range(3):
        async with get_db_session() as db_sess:
            await action_service.increment_attempts([event.action.id], db_sess)

    await make_consumer(moderator_service, executor).process_events([event])

    assert executor.calls == []
    assert (await get_row(event.action.id)).status == Status.FAILED
    assert await outbox_topics(event.action.id) == [DLQ_TOPIC]


@pytest.mark.asyncio(loop_scope="session")
async def test_missing_executor_counts_as_a_failed_attempt(
    moderator_service, create_user
):
    moderator = await make_platform_moderator(
        moderator_service, create_user(), ModeratorPlatform.TWITCH
    )
    event = make_twitch_event(moderator.id)

    # Only a Discord executor is configured.
    await make_consumer(moderator_service, FakeExecutor()).process_events([event])

    row = await get_row(event.action.id)
    assert row.status == Status.PENDING
    assert row.attempts == 1
    assert await outbox_topics(event.action.id) == [RETRY_TOPIC]


@pytest.mark.asyncio(loop_scope="session")
async def test_batch_persists_results_and_audit_logs_together(
    moderator_service, create_user
):
    moderator = await _discord_moderator(moderator_service, create_user)
    audit_service = ModeratorActionAuditService()
    audit_service.record_many = AsyncMock(wraps=audit_service.record_many)
    events = [make_discord_event(moderator.id) for _ in range(3)]
    consumer = make_consumer(
        moderator_service, FakeExecutor(PERFORMED), audit_service=audit_service
    )
    consumer._action_service.update_status_many = AsyncMock(
        wraps=consumer._action_service.update_status_many
    )

    await consumer.process_events(events)

    # One audit insert per transaction: the planning one has nothing to record.
    entries = [call.args[0] for call in audit_service.record_many.await_args_list]
    assert [len(batch) for batch in entries] == [0, 3]
    complete_calls = [
        call.args[0]
        for call in consumer._action_service.update_status_many.await_args_list
        if call.args[1] == Status.COMPLETE and call.args[0]
    ]
    assert complete_calls == [{event.action.id for event in events}]
    for event in events:
        assert (await get_row(event.action.id)).status == Status.COMPLETE


@pytest.mark.asyncio(loop_scope="session")
async def test_ignores_events_of_deleted_moderators(moderator_service):
    executor = FakeExecutor()
    event = make_discord_event(uuid.uuid4())

    await make_consumer(moderator_service, executor).process_events([event])

    assert executor.calls == []
    assert await get_row(event.action.id) is None
