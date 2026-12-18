import uuid
from types import SimpleNamespace

import httpx
import pytest

from api.app import app
from api.deps import get_jwt_service
from config import JWT_COOKIE_ALIAS, KAFKA_MODERATOR_ACTIONS_TOPIC
from core.db.session import get_db_session
from moderator.enums import (
    ModeratorActionAuditEvent,
    ModeratorActionStatus,
    ModeratorPlatform,
)
from moderator.event import parse_action_requested_event
from user.model import User

from .consumer_util import outbox_payloads
from .util import (
    get_row,
    make_action_service,
    make_discord_event,
    make_platform_moderator,
    persist_events,
    set_status,
)


async def _token(user_id: uuid.UUID) -> str:
    """Logs ``user_id`` in the way the API does, returning its JWT."""
    async with get_db_session() as db_sess:
        user = await db_sess.get(User, user_id)
        return await get_jwt_service().set_token(
            SimpleNamespace(id=user.id, email=user.email), db_sess
        )


async def _client(user_id: uuid.UUID | None = None) -> httpx.AsyncClient:
    cookies = {JWT_COOKIE_ALIAS: await _token(user_id)} if user_id else None
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        cookies=cookies,
    )


async def _setup(moderator_service, create_user, *statuses):
    user_id = create_user()
    moderator = await make_platform_moderator(
        moderator_service, user_id, ModeratorPlatform.DISCORD
    )
    events = [make_discord_event(moderator.id) for _ in statuses]
    await persist_events(make_action_service(moderator_service), *events)
    for event, status in zip(events, statuses):
        await set_status(event.action.id, status)
    return user_id, moderator, events


def _url(moderator_id, suffix=""):
    return f"/api/v1/moderators/{moderator_id}{suffix}"


@pytest.mark.asyncio(loop_scope="session")
async def test_list_actions_returns_the_moderators_actions(
    moderator_service, create_user
):
    user_id, moderator, events = await _setup(
        moderator_service,
        create_user,
        ModeratorActionStatus.PENDING,
        ModeratorActionStatus.AWAITING_APPROVAL,
    )

    async with await _client(user_id) as client:
        rsp = await client.get(_url(moderator.id, "/action"))
        filtered = await client.get(
            _url(moderator.id, "/action"), params={"status": "awaiting_approval"}
        )

    assert rsp.status_code == 200
    body = rsp.json()
    assert body["page"] == 1
    assert body["size"] == 2
    assert body["has_next"] is False
    assert {item["id"] for item in body["data"]} == {
        str(event.action.id) for event in events
    }
    filtered_body = filtered.json()
    assert filtered_body["page"] == 1
    assert filtered_body["size"] == 1
    assert filtered_body["has_next"] is False
    assert [item["id"] for item in filtered_body["data"]] == [
        str(events[1].action.id)
    ]
    assert filtered_body["data"][0]["context"] == events[1].execution_context()


@pytest.mark.asyncio(loop_scope="session")
async def test_list_actions_paginates(moderator_service, create_user):
    user_id, moderator, events = await _setup(
        moderator_service,
        create_user,
        ModeratorActionStatus.PENDING,
        ModeratorActionStatus.PENDING,
        ModeratorActionStatus.PENDING,
    )

    async with await _client(user_id) as client:
        first = await client.get(
            _url(moderator.id, "/action"), params={"page": 1, "limit": 2}
        )
        second = await client.get(
            _url(moderator.id, "/action"), params={"page": 2, "limit": 2}
        )

    assert first.status_code == 200
    first_body = first.json()
    assert first_body["page"] == 1
    assert first_body["size"] == 2
    assert first_body["has_next"] is True
    assert len(first_body["data"]) == 2

    assert second.status_code == 200
    second_body = second.json()
    assert second_body["page"] == 2
    assert second_body["size"] == 1
    assert second_body["has_next"] is False
    assert len(second_body["data"]) == 1

    listed_ids = {
        item["id"] for item in first_body["data"] + second_body["data"]
    }
    assert listed_ids == {str(event.action.id) for event in events}


@pytest.mark.asyncio(loop_scope="session")
async def test_get_action_returns_action_with_audit_trail(
    moderator_service, create_user
):
    user_id, moderator, [event] = await _setup(
        moderator_service, create_user, ModeratorActionStatus.AWAITING_APPROVAL
    )

    async with await _client(user_id) as client:
        await client.post(
            _url(moderator.id, "/actions/reject"),
            json={"action_id": str(event.action.id)},
        )
        rsp = await client.get(_url(moderator.id, f"/action/{event.action.id}"))

    assert rsp.status_code == 200
    body = rsp.json()
    assert body["id"] == str(event.action.id)
    assert body["status"] == "rejected"
    assert body["params"] == event.action.model_dump(mode="json")
    assert [(log["event"], log["requester"]) for log in body["audit_logs"]] == [
        ("rejected", str(user_id))
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_approve_uses_the_jwt_subject_as_requester(
    moderator_service, create_user
):
    user_id, moderator, [event] = await _setup(
        moderator_service, create_user, ModeratorActionStatus.AWAITING_APPROVAL
    )

    async with await _client(user_id) as client:
        rsp = await client.post(
            _url(moderator.id, "/actions/approve"),
            json={"action_id": str(event.action.id)},
        )

    assert rsp.status_code == 200
    assert rsp.json()["status"] == "approved"
    assert (await get_row(event.action.id)).status == ModeratorActionStatus.APPROVED
    [payload] = await outbox_payloads(event.action.id, KAFKA_MODERATOR_ACTIONS_TOPIC)
    requested = parse_action_requested_event(payload)
    assert requested.requester == str(user_id)
    assert requested.action == event.action


@pytest.mark.asyncio(loop_scope="session")
async def test_reject_records_the_jwt_subject(moderator_service, create_user):
    user_id, moderator, [event] = await _setup(
        moderator_service, create_user, ModeratorActionStatus.AWAITING_APPROVAL
    )

    async with await _client(user_id) as client:
        rsp = await client.post(
            _url(moderator.id, "/actions/reject"),
            json={"action_id": str(event.action.id)},
        )
        detail = await client.get(_url(moderator.id, f"/action/{event.action.id}"))

    assert rsp.status_code == 200
    assert rsp.json()["status"] == "rejected"
    assert detail.json()["audit_logs"][0]["event"] == ModeratorActionAuditEvent.REJECTED
    assert detail.json()["audit_logs"][0]["requester"] == str(user_id)
    assert await outbox_payloads(event.action.id, KAFKA_MODERATOR_ACTIONS_TOPIC) == []


@pytest.mark.parametrize("decision", ["approve", "reject"])
@pytest.mark.asyncio(loop_scope="session")
async def test_decisions_conflict_unless_awaiting_approval(
    moderator_service, create_user, decision
):
    user_id, moderator, [event] = await _setup(
        moderator_service, create_user, ModeratorActionStatus.PENDING
    )

    async with await _client(user_id) as client:
        rsp = await client.post(
            _url(moderator.id, f"/actions/{decision}"),
            json={"action_id": str(event.action.id)},
        )

    assert rsp.status_code == 409


@pytest.mark.parametrize("decision", ["approve", "reject"])
@pytest.mark.asyncio(loop_scope="session")
async def test_decisions_on_unknown_actions_are_not_found(
    moderator_service, create_user, decision
):
    user_id, moderator, _ = await _setup(moderator_service, create_user)

    async with await _client(user_id) as client:
        rsp = await client.post(
            _url(moderator.id, f"/actions/{decision}"),
            json={"action_id": str(uuid.uuid4())},
        )
        invalid = await client.post(
            _url(moderator.id, f"/actions/{decision}"), json={}
        )

    assert rsp.status_code == 404
    assert invalid.status_code == 422


@pytest.mark.asyncio(loop_scope="session")
async def test_other_users_cannot_see_or_decide_actions(
    moderator_service, create_user
):
    _, moderator, [event] = await _setup(
        moderator_service, create_user, ModeratorActionStatus.AWAITING_APPROVAL
    )

    async with await _client(create_user()) as client:
        listed = await client.get(_url(moderator.id, "/action"))
        fetched = await client.get(_url(moderator.id, f"/action/{event.action.id}"))
        approved = await client.post(
            _url(moderator.id, "/actions/approve"),
            json={"action_id": str(event.action.id)},
        )

    assert (listed.status_code, fetched.status_code, approved.status_code) == (
        404,
        404,
        404,
    )
    assert (
        await get_row(event.action.id)
    ).status == ModeratorActionStatus.AWAITING_APPROVAL


@pytest.mark.asyncio(loop_scope="session")
async def test_action_endpoints_require_authentication(
    moderator_service, create_user
):
    _, moderator, [event] = await _setup(
        moderator_service, create_user, ModeratorActionStatus.AWAITING_APPROVAL
    )

    async with await _client() as client:
        listed = await client.get(_url(moderator.id, "/action"))
        approved = await client.post(
            _url(moderator.id, "/actions/approve"),
            json={"action_id": str(event.action.id)},
        )

    assert listed.status_code == 401
    assert approved.status_code == 401
