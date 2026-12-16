import asyncio

import pytest

from auth.exception import (
    EmailNotVerifiedException,
    InvalidVerificationCodeException,
)
from auth.schema import LoginRequest
from core.db.session import get_db_session
from user.model import User

from .util import (
    extract_verification_code,
    make_register,
    make_verify_email,
    verification_code_key,
    verification_user_key,
)


async def _register(auth_service, email_service):
    request = make_register()
    async with get_db_session() as db_sess:
        user = await auth_service.register(request, db_sess)
        await db_sess.commit()
    code = extract_verification_code(email_service.sent[-1])
    return request, user, code


async def _load_user(user_id):
    async with get_db_session() as db_sess:
        return await db_sess.get(User, user_id)


@pytest.mark.asyncio(loop_scope="session")
async def test_verify_email_marks_user_verified_and_consumes_code(
    auth_service, email_service, redis_client
):
    request, user, code = await _register(auth_service, email_service)
    code_key = verification_code_key(code)
    user_key = verification_user_key(user.id)

    async with get_db_session() as db_sess:
        result = await auth_service.verify_email(
            make_verify_email(code), db_sess
        )
        await db_sess.commit()

    assert result.id == user.id
    assert result.verified_at is not None
    assert await redis_client.get(code_key) is None
    assert await redis_client.get(user_key) is None

    stored = await _load_user(user.id)
    assert stored.verified_at is not None

    async with get_db_session() as db_sess:
        logged_in = await auth_service.login(
            LoginRequest(email=request.email, password=request.password),
            db_sess,
        )
        await db_sess.commit()
    assert logged_in.id == user.id


@pytest.mark.asyncio(loop_scope="session")
async def test_verify_email_accepts_raw_code(auth_service, email_service):
    _, user, code = await _register(auth_service, email_service)

    async with get_db_session() as db_sess:
        result = await auth_service.verify_email(code, db_sess)
        await db_sess.commit()

    assert result.id == user.id
    assert result.verified_at is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_verify_email_rejects_unknown_code(auth_service):
    with pytest.raises(InvalidVerificationCodeException):
        async with get_db_session() as db_sess:
            await auth_service.verify_email(
                make_verify_email("000000"), db_sess
            )


@pytest.mark.asyncio(loop_scope="session")
async def test_verify_email_rejects_expired_code(
    auth_service, email_service, redis_client
):
    _, user, code = await _register(auth_service, email_service)
    code_key = verification_code_key(code)
    assert await redis_client.pexpire(code_key, 1)
    await asyncio.sleep(0.05)
    assert await redis_client.get(code_key) is None

    with pytest.raises(InvalidVerificationCodeException):
        async with get_db_session() as db_sess:
            await auth_service.verify_email(make_verify_email(code), db_sess)

    stored = await _load_user(user.id)
    assert stored.verified_at is None


@pytest.mark.asyncio(loop_scope="session")
async def test_verify_email_rejects_code_when_user_no_longer_exists(
    auth_service, email_service, user_service
):
    _, user, code = await _register(auth_service, email_service)

    async with get_db_session() as db_sess:
        await user_service.delete(user.id, db_sess)
        await db_sess.commit()

    with pytest.raises(InvalidVerificationCodeException):
        async with get_db_session() as db_sess:
            await auth_service.verify_email(make_verify_email(code), db_sess)


@pytest.mark.asyncio(loop_scope="session")
async def test_verify_email_rejects_reused_code(auth_service, email_service):
    _, user, code = await _register(auth_service, email_service)

    async with get_db_session() as db_sess:
        await auth_service.verify_email(make_verify_email(code), db_sess)
        await db_sess.commit()

    with pytest.raises(InvalidVerificationCodeException):
        async with get_db_session() as db_sess:
            await auth_service.verify_email(make_verify_email(code), db_sess)


@pytest.mark.asyncio(loop_scope="session")
async def test_verify_email_rejects_malformed_session(
    auth_service, email_service, redis_client
):
    _, user, code = await _register(auth_service, email_service)
    await redis_client.set(verification_code_key(code), "not-json", ex=60)

    with pytest.raises(InvalidVerificationCodeException):
        async with get_db_session() as db_sess:
            await auth_service.verify_email(make_verify_email(code), db_sess)

    stored = await _load_user(user.id)
    assert stored.verified_at is None


@pytest.mark.asyncio(loop_scope="session")
async def test_login_raises_for_unverified_user(auth_service, email_service):
    request = make_register()
    async with get_db_session() as db_sess:
        await auth_service.register(request, db_sess)
        await db_sess.commit()

    with pytest.raises(EmailNotVerifiedException):
        async with get_db_session() as db_sess:
            await auth_service.login(
                LoginRequest(email=request.email, password=request.password),
                db_sess,
            )
