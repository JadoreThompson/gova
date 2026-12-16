import asyncio
import json

import pytest
from pydantic import ValidationError

from auth.exception import (
    InvalidCredentialsException,
    InvalidPasswordResetTokenException,
    PasswordMismatchException,
)
from auth.schema import LoginRequest
from core.db.session import get_db_session
from user.model import User

from .util import (
    extract_reset_token,
    make_create,
    make_forgot_password,
    make_reset_password,
    reset_token_key,
    reset_user_key,
)


async def _create_user_and_login(user_service, auth_service, password="password-1"):
    request = make_create(password=password)
    async with get_db_session() as db_sess:
        user = await user_service.create(request, db_sess)
        await user_service.mark_verified(user.id, db_sess)
        await db_sess.commit()

    async with get_db_session() as db_sess:
        await auth_service.login(
            LoginRequest(email=request.email, password=request.password),
            db_sess,
        )
        await db_sess.commit()

    return request, user


async def _request_password_reset(
    auth_service, email_service, email: str
) -> str:
    async with get_db_session() as db_sess:
        await auth_service.forgot_password(make_forgot_password(email), db_sess)
        await db_sess.commit()
    return extract_reset_token(email_service.sent[-1])


async def _load_user(user_id):
    async with get_db_session() as db_sess:
        return await db_sess.get(User, user_id)


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_hashes_new_password_and_clears_jwt_token(
    user_service, auth_service, email_service, redis_client
):
    request, user = await _create_user_and_login(user_service, auth_service)
    token = await _request_password_reset(
        auth_service, email_service, request.email
    )
    before = await _load_user(user.id)
    old_hash = before.password
    old_jwt_token = before.jwt_token
    assert old_jwt_token is not None

    async with get_db_session() as db_sess:
        result = await auth_service.reset_password(
            token,
            make_reset_password(password="new-password-1"),
            db_sess,
        )
        await db_sess.commit()

    assert result.id == user.id
    after = await _load_user(user.id)
    assert after.password != old_hash
    assert user_service.verify_password(after.password, "new-password-1")
    assert not user_service.verify_password(after.password, "password-1")
    assert after.jwt_token is None
    assert await redis_client.get(reset_token_key(token)) is None
    assert await redis_client.get(reset_user_key(user.id)) is None

    with pytest.raises(InvalidCredentialsException):
        async with get_db_session() as db_sess:
            await auth_service.login(
                LoginRequest(email=request.email, password="password-1"),
                db_sess,
            )

    async with get_db_session() as db_sess:
        logged_in = await auth_service.login(
            LoginRequest(email=request.email, password="new-password-1"),
            db_sess,
        )
        await db_sess.commit()
    assert logged_in.id == user.id


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_requires_matching_passwords(
    user_service, auth_service, email_service, redis_client
):
    request, user = await _create_user_and_login(user_service, auth_service)
    token = await _request_password_reset(
        auth_service, email_service, request.email
    )
    before = await _load_user(user.id)

    reset_request = make_reset_password(password="new-password-1")
    reset_request.confirm_password = "different-password-2"

    with pytest.raises(PasswordMismatchException):
        async with get_db_session() as db_sess:
            await auth_service.reset_password(token, reset_request, db_sess)

    after = await _load_user(user.id)
    assert after.password == before.password
    assert after.jwt_token == before.jwt_token
    assert await redis_client.get(reset_token_key(token)) is not None


def test_reset_password_request_rejects_mismatched_passwords():
    with pytest.raises(ValidationError):
        make_reset_password(
            password="new-password-1",
            confirm_password="different-password-2",
        )


def test_reset_password_request_rejects_empty_password():
    with pytest.raises(ValidationError):
        make_reset_password(password="", confirm_password="")


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_rejects_unknown_token(
    user_service, auth_service
):
    request, user = await _create_user_and_login(user_service, auth_service)
    before = await _load_user(user.id)

    with pytest.raises(InvalidPasswordResetTokenException):
        async with get_db_session() as db_sess:
            await auth_service.reset_password(
                "unknown-token", make_reset_password(), db_sess
            )

    after = await _load_user(user.id)
    assert after.password == before.password
    assert after.jwt_token == before.jwt_token


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_rejects_expired_token(
    user_service, auth_service, email_service, redis_client
):
    request, user = await _create_user_and_login(user_service, auth_service)
    token = await _request_password_reset(
        auth_service, email_service, request.email
    )
    before = await _load_user(user.id)

    token_key = reset_token_key(token)
    assert await redis_client.pexpire(token_key, 1)
    await asyncio.sleep(0.05)
    assert await redis_client.get(token_key) is None

    with pytest.raises(InvalidPasswordResetTokenException):
        async with get_db_session() as db_sess:
            await auth_service.reset_password(
                token, make_reset_password(), db_sess
            )

    after = await _load_user(user.id)
    assert after.password == before.password
    assert after.jwt_token == before.jwt_token


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_rejects_used_token(
    user_service, auth_service, email_service
):
    request, user = await _create_user_and_login(user_service, auth_service)
    token = await _request_password_reset(
        auth_service, email_service, request.email
    )

    async with get_db_session() as db_sess:
        await auth_service.reset_password(
            token, make_reset_password(password="new-password-1"), db_sess
        )
        await db_sess.commit()

    with pytest.raises(InvalidPasswordResetTokenException):
        async with get_db_session() as db_sess:
            await auth_service.reset_password(
                token, make_reset_password(password="new-password-2"), db_sess
            )

    after = await _load_user(user.id)
    assert user_service.verify_password(after.password, "new-password-1")


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_rejects_token_for_another_operation(
    user_service, auth_service, email_service, redis_client
):
    request, user = await _create_user_and_login(user_service, auth_service)
    token = await _request_password_reset(
        auth_service, email_service, request.email
    )
    before = await _load_user(user.id)

    token_key = reset_token_key(token)
    payload = json.loads(await redis_client.get(token_key))
    payload["purpose"] = "other_operation"
    await redis_client.set(token_key, json.dumps(payload), ex=60)

    with pytest.raises(InvalidPasswordResetTokenException):
        async with get_db_session() as db_sess:
            await auth_service.reset_password(
                token, make_reset_password(), db_sess
            )

    after = await _load_user(user.id)
    assert after.password == before.password
    assert after.jwt_token == before.jwt_token


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_rejects_malformed_session(
    user_service, auth_service, email_service, redis_client
):
    request, user = await _create_user_and_login(user_service, auth_service)
    token = await _request_password_reset(
        auth_service, email_service, request.email
    )
    before = await _load_user(user.id)

    await redis_client.set(reset_token_key(token), "not-json", ex=60)

    with pytest.raises(InvalidPasswordResetTokenException):
        async with get_db_session() as db_sess:
            await auth_service.reset_password(
                token, make_reset_password(), db_sess
            )

    after = await _load_user(user.id)
    assert after.password == before.password
    assert after.jwt_token == before.jwt_token


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_rejects_replaced_token(
    user_service, auth_service, email_service
):
    request, user = await _create_user_and_login(user_service, auth_service)
    first_token = await _request_password_reset(
        auth_service, email_service, request.email
    )
    second_token = await _request_password_reset(
        auth_service, email_service, request.email
    )
    before = await _load_user(user.id)

    with pytest.raises(InvalidPasswordResetTokenException):
        async with get_db_session() as db_sess:
            await auth_service.reset_password(
                first_token, make_reset_password(), db_sess
            )

    after = await _load_user(user.id)
    assert after.password == before.password

    async with get_db_session() as db_sess:
        await auth_service.reset_password(
            second_token, make_reset_password(), db_sess
        )
        await db_sess.commit()

    after = await _load_user(user.id)
    assert user_service.verify_password(after.password, "new-password-1")


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_password_only_updates_token_owner(
    user_service, auth_service, email_service
):
    request, owner = await _create_user_and_login(user_service, auth_service)
    other_request, other = await _create_user_and_login(
        user_service, auth_service, password="other-password-1"
    )
    token = await _request_password_reset(
        auth_service, email_service, request.email
    )
    other_before = await _load_user(other.id)

    async with get_db_session() as db_sess:
        await auth_service.reset_password(
            token, make_reset_password(password="new-password-1"), db_sess
        )
        await db_sess.commit()

    owner_after = await _load_user(owner.id)
    other_after = await _load_user(other.id)
    assert user_service.verify_password(owner_after.password, "new-password-1")
    assert other_after.password == other_before.password
    assert other_after.jwt_token == other_before.jwt_token
    assert other_request.email != request.email
