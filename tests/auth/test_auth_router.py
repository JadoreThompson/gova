import uuid

import httpx
import pytest

from api.app import app
from api.deps import get_auth_service
from core.db.session import get_db_session
from user.schema import UserCreate

from .util import extract_verification_code, make_register


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


@pytest.fixture
def override_auth_service(auth_service):
    app.dependency_overrides[get_auth_service] = lambda: auth_service
    try:
        yield auth_service
    finally:
        app.dependency_overrides.pop(get_auth_service, None)


@pytest.mark.asyncio(loop_scope="session")
async def test_register_verify_and_login_endpoints(
    user_service, override_auth_service, email_service
):
    request = make_register()

    async with _client() as client:
        register_response = await client.post(
            "/api/v1/auth/register",
            json={"email": request.email, "password": request.password},
        )
        assert register_response.status_code == 201
        assert register_response.json()["email"] == request.email
        assert register_response.json()["connections"] == []
        assert "verified_at" not in register_response.json()

        code = extract_verification_code(email_service.sent[-1])
        verify_response = await client.post(
            "/api/v1/auth/verify-email",
            json={"code": code},
        )
        assert verify_response.status_code == 204

        login_response = await client.post(
            "/api/v1/auth/login",
            json={"email": request.email, "password": request.password},
        )
        assert login_response.status_code == 204


@pytest.mark.asyncio(loop_scope="session")
async def test_login_unverified_returns_error_code(
    user_service, override_auth_service
):
    request = make_register()
    async with get_db_session() as db_sess:
        await user_service.create(
            UserCreate(
                username=request.email,
                email=request.email,
                password=request.password,
            ),
            db_sess,
        )
        await db_sess.commit()

    async with _client() as client:
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": request.email, "password": request.password},
        )

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Email not verified",
        "code": "EMAIL_NOT_VERIFIED",
    }
    assert "set-cookie" not in response.headers


@pytest.mark.asyncio(loop_scope="session")
async def test_resend_verification_endpoint(
    override_auth_service, email_service
):
    request = make_register()
    async with _client() as client:
        register_response = await client.post(
            "/api/v1/auth/register",
            json={"email": request.email, "password": request.password},
        )
        assert register_response.status_code == 201

        response = await client.post(
            "/api/v1/auth/resend-verification",
            json={"email": request.email},
        )

    assert response.status_code == 202
    assert len(email_service.sent) == 2
    assert email_service.sent[-1].recipient == request.email


@pytest.mark.asyncio(loop_scope="session")
async def test_resend_verification_is_limited_to_five_per_day(
    override_auth_service, redis_client
):
    email = f"limit-{uuid.uuid4().hex}@example.com"
    match = f"rate_limit:resend_verification:email:{email}*"

    async with _client() as client:
        for _ in range(5):
            response = await client.post(
                "/api/v1/auth/resend-verification",
                json={"email": email},
            )
            assert response.status_code == 202

        limited = await client.post(
            "/api/v1/auth/resend-verification",
            json={"email": email},
        )

    assert limited.status_code == 429

    keys = [key async for key in redis_client.scan_iter(match=match)]
    assert keys
    for key in keys:
        ttl = await redis_client.ttl(key)
        assert 0 < ttl <= 2 * 86400
        await redis_client.delete(key)
