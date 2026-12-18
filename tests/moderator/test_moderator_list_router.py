import uuid
from types import SimpleNamespace

import httpx
import pytest

from api.app import app
from api.deps import get_jwt_service
from config import JWT_COOKIE_ALIAS
from core.db.session import get_db_session
from user.model import User

from .util import make_moderator


async def _token(user_id: uuid.UUID) -> str:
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


@pytest.mark.asyncio(loop_scope="session")
async def test_list_moderators_returns_paginated_response(
    moderator_service, create_user
):
    user_id = create_user()
    other_user_id = create_user()
    moderators = [
        await make_moderator(moderator_service, user_id, name=f"Moderator {index}")
        for index in range(3)
    ]
    await make_moderator(moderator_service, other_user_id, name="Other")

    async with await _client(user_id) as client:
        first = await client.get("/api/v1/moderators/", params={"limit": 2})
        second = await client.get(
            "/api/v1/moderators/", params={"page": 2, "limit": 2}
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

    items = first_body["data"] + second_body["data"]
    assert {item["id"] for item in items} == {
        str(moderator.id) for moderator in moderators
    }
    assert all(item["name"] != "Other" for item in items)
