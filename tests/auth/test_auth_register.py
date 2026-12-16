import hashlib

import pytest
from pydantic import ValidationError

from auth.exception import InvalidCredentialsException
from auth.schema import LoginRequest, RegisterRequest
from auth.schema import EmailVerificationSession
from config import EMAIL_VERIFICATION_EXPIRY_SECS
from core.db.session import get_db_session
from user.exception import UserAlreadyExistsException
from user.model import User
from user.schema import UserResponse

from .util import (
    extract_verification_code,
    make_register,
    verification_code_key,
    verification_user_key,
)


@pytest.mark.asyncio(loop_scope="session")
async def test_register_creates_unverified_user_and_sends_code(
    auth_service, email_service, redis_client, user_service
):
    request = make_register()

    async with get_db_session() as db_sess:
        result = await auth_service.register(request, db_sess)
        await db_sess.commit()

    assert isinstance(result, UserResponse)
    assert result.email == request.email
    assert result.verified_at is None

    async with get_db_session() as db_sess:
        stored = await db_sess.get(User, result.id)

    assert stored is not None
    assert stored.email == request.email
    assert stored.verified_at is None
    assert stored.password != request.password
    assert user_service.verify_password(stored.password, request.password)

    assert len(email_service.sent) == 1
    email = email_service.sent[0]
    assert email.recipient == request.email
    assert email.subject == "Verify your Gova email"
    assert "24 hours" in email.body

    code = extract_verification_code(email)
    code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    code_key = verification_code_key(code)
    user_key = verification_user_key(result.id)

    raw_session = await redis_client.get(code_key)
    assert raw_session is not None
    session = EmailVerificationSession.model_validate_json(raw_session)
    assert session.user_id == result.id
    assert code not in raw_session
    assert await redis_client.get(user_key) == code_hash

    code_ttl = await redis_client.ttl(code_key)
    user_ttl = await redis_client.ttl(user_key)
    assert 0 < code_ttl <= EMAIL_VERIFICATION_EXPIRY_SECS
    assert 0 < user_ttl <= EMAIL_VERIFICATION_EXPIRY_SECS


@pytest.mark.asyncio(loop_scope="session")
async def test_register_raises_when_email_already_exists(
    auth_service, email_service
):
    request = make_register()

    async with get_db_session() as db_sess:
        await auth_service.register(request, db_sess)
        await db_sess.commit()

    duplicate = RegisterRequest(email=request.email, password="other-password-1")

    with pytest.raises(UserAlreadyExistsException):
        async with get_db_session() as db_sess:
            await auth_service.register(duplicate, db_sess)
            await db_sess.commit()

    assert len(email_service.sent) == 1


@pytest.mark.asyncio(loop_scope="session")
async def test_register_trims_email_whitespace(auth_service):
    email = f"  {make_register().email}  "
    request = make_register(email=email)

    async with get_db_session() as db_sess:
        result = await auth_service.register(request, db_sess)
        await db_sess.commit()

    assert result.email == email.strip()


def test_register_request_rejects_blank_email():
    with pytest.raises(ValidationError):
        RegisterRequest(email="   ", password="password-1")


def test_register_request_rejects_empty_password():
    with pytest.raises(ValidationError):
        RegisterRequest(email="user@example.com", password="")


@pytest.mark.asyncio(loop_scope="session")
async def test_registered_user_can_login_after_verification(
    auth_service, email_service, user_service
):
    request = make_register()
    async with get_db_session() as db_sess:
        await auth_service.register(request, db_sess)
        await db_sess.commit()

    with pytest.raises(InvalidCredentialsException):
        async with get_db_session() as db_sess:
            await auth_service.login(
                LoginRequest(email=request.email, password="wrong-password"),
                db_sess,
            )

    code = extract_verification_code(email_service.sent[-1])
    async with get_db_session() as db_sess:
        await auth_service.verify_email(code, db_sess)
        await db_sess.commit()

    async with get_db_session() as db_sess:
        logged_in = await auth_service.login(
            LoginRequest(email=request.email, password=request.password),
            db_sess,
        )
        await db_sess.commit()

    assert logged_in.email == request.email
