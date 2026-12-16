import hashlib

import pytest
from pydantic import ValidationError

from auth.enums import PasswordResetPurpose
from auth.schema import ForgotPasswordRequest, PasswordResetSession
from config import FRONTEND_BASE_URL, PASSWORD_RESET_EXPIRY_SECS
from core.db.session import get_db_session

from .util import (
    extract_reset_token,
    make_create,
    make_forgot_password,
    reset_token_key,
    reset_user_key,
)


async def _create_user(user_service, email: str | None = None):
    request = make_create(email=email) if email else make_create()
    async with get_db_session() as db_sess:
        user = await user_service.create(request, db_sess)
        await db_sess.commit()
    return request, user


@pytest.mark.asyncio(loop_scope="session")
async def test_forgot_password_sends_reset_email_and_persists_token(
    user_service, auth_service, email_service, redis_client
):
    request, user = await _create_user(user_service)

    async with get_db_session() as db_sess:
        await auth_service.forgot_password(
            make_forgot_password(request.email), db_sess
        )
        await db_sess.commit()

    assert len(email_service.sent) == 1
    email = email_service.sent[0]
    assert email.recipient == request.email
    assert email.subject == "Reset your Gova password"
    assert f"{FRONTEND_BASE_URL}/reset-password?token=" in email.body

    token = extract_reset_token(email)
    assert token
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    token_key = reset_token_key(token)
    user_key = reset_user_key(user.id)

    assert await redis_client.get(user_key) == token_hash
    raw_session = await redis_client.get(token_key)
    assert raw_session is not None
    session = PasswordResetSession.model_validate_json(raw_session)
    assert session.user_id == user.id
    assert session.purpose == PasswordResetPurpose.FORGOT_PASSWORD
    assert token not in raw_session

    token_ttl = await redis_client.ttl(token_key)
    user_ttl = await redis_client.ttl(user_key)
    assert 0 < token_ttl <= PASSWORD_RESET_EXPIRY_SECS
    assert 0 < user_ttl <= PASSWORD_RESET_EXPIRY_SECS


@pytest.mark.asyncio(loop_scope="session")
async def test_forgot_password_ignores_unknown_email(
    auth_service, email_service
):
    async with get_db_session() as db_sess:
        await auth_service.forgot_password(
            make_forgot_password("missing@example.com"), db_sess
        )
        await db_sess.commit()

    assert email_service.sent == []


@pytest.mark.asyncio(loop_scope="session")
async def test_forgot_password_replaces_existing_reset_token(
    user_service, auth_service, email_service, redis_client
):
    request, user = await _create_user(user_service)

    async with get_db_session() as db_sess:
        await auth_service.forgot_password(
            make_forgot_password(request.email), db_sess
        )
        await db_sess.commit()
    first_token = extract_reset_token(email_service.sent[-1])

    async with get_db_session() as db_sess:
        await auth_service.forgot_password(
            make_forgot_password(request.email), db_sess
        )
        await db_sess.commit()
    second_token = extract_reset_token(email_service.sent[-1])

    assert first_token != second_token
    assert await redis_client.get(reset_token_key(first_token)) is None
    assert await redis_client.get(reset_token_key(second_token)) is not None
    assert await redis_client.get(reset_user_key(user.id)) == hashlib.sha256(
        second_token.encode("utf-8")
    ).hexdigest()


def test_forgot_password_request_trims_whitespace():
    request = ForgotPasswordRequest(email="  user@example.com  ")
    assert request.email == "user@example.com"


def test_forgot_password_request_rejects_blank_email():
    with pytest.raises(ValidationError):
        ForgotPasswordRequest(email="   ")
