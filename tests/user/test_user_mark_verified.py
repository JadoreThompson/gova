import uuid

import pytest

from core.db.session import get_db_session
from user.exception import UserNotFoundException
from user.model import User
from user.schema import UserResponse

from .util import make_create


@pytest.mark.asyncio(loop_scope="session")
async def test_mark_verified_sets_verified_at(user_service):
    async with get_db_session() as db_sess:
        user = await user_service.create(make_create(), db_sess)
        await db_sess.commit()

    assert user.verified_at is None

    async with get_db_session() as db_sess:
        result = await user_service.mark_verified(user.id, db_sess)
        await db_sess.commit()

    assert isinstance(result, UserResponse)
    assert result.id == user.id
    assert result.verified_at is not None

    async with get_db_session() as db_sess:
        stored = await db_sess.get(User, user.id)

    assert stored.verified_at is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_mark_verified_raises_when_user_missing(user_service):
    with pytest.raises(UserNotFoundException):
        async with get_db_session() as db_sess:
            await user_service.mark_verified(uuid.uuid4(), db_sess)
