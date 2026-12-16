import pytest
from pydantic import ValidationError

from auth.exception import InvalidVerificationCodeException
from auth.schema import ResendVerificationRequest
from config import EMAIL_VERIFICATION_EXPIRY_SECS
from core.db.session import get_db_session

from .util import (
    extract_verification_code,
    make_register,
    make_resend_verification,
    make_verify_email,
    verification_code_key,
    verification_user_key,
)


async def _register_unverified(auth_service, email_service):
    request = make_register()
    async with get_db_session() as db_sess:
        user = await auth_service.register(request, db_sess)
        await db_sess.commit()
    return request, user, extract_verification_code(email_service.sent[-1])


@pytest.mark.asyncio(loop_scope="session")
async def test_resend_verification_sends_new_code_and_replaces_old(
    auth_service, email_service, redis_client
):
    request, user, old_code = await _register_unverified(
        auth_service, email_service
    )
    old_code_key = verification_code_key(old_code)

    async with get_db_session() as db_sess:
        await auth_service.resend_verification(
            make_resend_verification(request.email), db_sess
        )
        await db_sess.commit()

    assert len(email_service.sent) == 2
    assert email_service.sent[-1].recipient == request.email
    new_code = extract_verification_code(email_service.sent[-1])
    assert new_code != old_code

    assert await redis_client.get(old_code_key) is None
    new_code_key = verification_code_key(new_code)
    assert await redis_client.get(new_code_key) is not None
    assert 0 < await redis_client.ttl(new_code_key) <= EMAIL_VERIFICATION_EXPIRY_SECS
    user_key = verification_user_key(user.id)
    assert 0 < await redis_client.ttl(user_key) <= EMAIL_VERIFICATION_EXPIRY_SECS

    with pytest.raises(InvalidVerificationCodeException):
        async with get_db_session() as db_sess:
            await auth_service.verify_email(make_verify_email(old_code), db_sess)

    async with get_db_session() as db_sess:
        verified = await auth_service.verify_email(
            make_verify_email(new_code), db_sess
        )
        await db_sess.commit()
    assert verified.id == user.id
    assert verified.verified_at is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_resend_verification_accepts_raw_email(auth_service, email_service):
    request, _, old_code = await _register_unverified(auth_service, email_service)

    async with get_db_session() as db_sess:
        await auth_service.resend_verification(request.email, db_sess)
        await db_sess.commit()

    assert len(email_service.sent) == 2
    assert extract_verification_code(email_service.sent[-1]) != old_code


@pytest.mark.asyncio(loop_scope="session")
async def test_resend_verification_ignores_unknown_email(
    auth_service, email_service
):
    async with get_db_session() as db_sess:
        await auth_service.resend_verification(
            make_resend_verification("missing@example.com"), db_sess
        )
        await db_sess.commit()

    assert email_service.sent == []


@pytest.mark.asyncio(loop_scope="session")
async def test_resend_verification_ignores_verified_user(
    auth_service, email_service
):
    request, user, code = await _register_unverified(auth_service, email_service)

    async with get_db_session() as db_sess:
        await auth_service.verify_email(make_verify_email(code), db_sess)
        await db_sess.commit()

    async with get_db_session() as db_sess:
        await auth_service.resend_verification(
            make_resend_verification(request.email), db_sess
        )
        await db_sess.commit()

    assert len(email_service.sent) == 1


@pytest.mark.asyncio(loop_scope="session")
async def test_resend_verification_trims_email(auth_service, email_service):
    request, _, _ = await _register_unverified(auth_service, email_service)

    async with get_db_session() as db_sess:
        await auth_service.resend_verification(
            make_resend_verification(f"  {request.email}  "), db_sess
        )
        await db_sess.commit()

    assert len(email_service.sent) == 2


def test_resend_verification_request_rejects_blank_email():
    with pytest.raises(ValidationError):
        ResendVerificationRequest(email="   ")
