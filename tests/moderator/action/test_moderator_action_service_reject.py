import pytest

from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from core.db.session import get_db_session
from moderator.enums import (
    ModeratorActionAuditEvent as AuditEvent,
    ModeratorActionStatus as Status,
    ModeratorPlatform,
)
from moderator.exception import (
    ModeratorActionNotAwaitingApprovalException,
    ModeratorNotFoundException,
)
from moderator.service.audit import ModeratorActionAuditService

from .consumer_util import FakeExecutor, make_consumer, outbox_payloads
from .util import (
    get_row,
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
    set_status,
)


async def _awaiting(moderator_service, user_id):
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    event = make_discord_event(moderator.id, requires_approval=True)
    await persist_events(make_action_service(moderator_service), event)
    await set_status(event.action.id, Status.AWAITING_APPROVAL)
    return moderator, event


async def _reject(moderator_service, moderator_id, action_id, user_id):
    async with get_db_session() as db_sess:
        return await make_action_service(moderator_service).reject(
            moderator_id, action_id, user_id, db_sess
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_reject_audits_and_does_not_request_execution(
    moderator_service, create_user
):
    user_id = create_user()
    moderator, pending = await _awaiting(moderator_service, user_id)

    rejected = await _reject(moderator_service, moderator.id, pending.action.id, user_id)

    assert rejected.status == Status.REJECTED
    assert (await get_row(pending.action.id)).status == Status.REJECTED
    async with get_db_session() as db_sess:
        logs = await ModeratorActionAuditService().list_for_action(
            pending.action.id, db_sess
        )
    assert [(log.event, log.requester) for log in logs] == [
        (AuditEvent.REJECTED, str(user_id))
    ]
    assert await outbox_payloads(pending.action.id, KAFKA_MODERATOR_ACTIONS_TOPIC) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_rejected_action_is_never_executed(moderator_service, create_user):
    user_id = create_user()
    moderator, pending = await _awaiting(moderator_service, user_id)
    await _reject(moderator_service, moderator.id, pending.action.id, user_id)
    executor = FakeExecutor()

    # Neither a redelivery of the original request nor a forged non-approval
    # request may execute it.
    await make_consumer(moderator_service, executor).process_events(
        [pending, pending.model_copy(update={"requires_approval": False})]
    )

    assert executor.calls == []
    assert (await get_row(pending.action.id)).status == Status.REJECTED


@pytest.mark.parametrize("status", [Status.PENDING, Status.APPROVED, Status.COMPLETE])
@pytest.mark.asyncio(loop_scope="session")
async def test_reject_requires_an_action_awaiting_approval(
    moderator_service, create_user, status
):
    user_id = create_user()
    moderator, pending = await _awaiting(moderator_service, user_id)
    await set_status(pending.action.id, status)

    with pytest.raises(ModeratorActionNotAwaitingApprovalException):
        await _reject(moderator_service, moderator.id, pending.action.id, user_id)

    assert (await get_row(pending.action.id)).status == status


@pytest.mark.asyncio(loop_scope="session")
async def test_reject_raises_for_moderator_of_another_user(
    moderator_service, create_user
):
    moderator, pending = await _awaiting(moderator_service, create_user())

    with pytest.raises(ModeratorNotFoundException):
        await _reject(moderator_service, moderator.id, pending.action.id, create_user())
