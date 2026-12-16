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
        assert register_response.json()["verified_at"] is None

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
