import pytest
import pytest_asyncio
import sqlalchemy as sa

from auth.event import parse_twitch_subscription_event
from auth.exception import TwitchAuthException
from auth.model import PlatformToken
from auth.service.twitch.auth import TwitchAuthService
from config import KAFKA_TWITCH_EVENTS_TOPIC
from core.db.session import get_db_session
from event.model import EventOutbox
from moderator.enums import ModeratorPlatform
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def cleanup_twitch_outbox():
    yield
    async with get_db_session() as db_sess:
        await db_sess.execute(
            sa.delete(EventOutbox).where(EventOutbox.topic == KAFKA_TWITCH_EVENTS_TOPIC)
        )
        await db_sess.commit()


def _make_service(
    access_token: str,
    refresh_token: str,
    event_publisher,
    *,
    profile: dict | None = None,
    profile_status: int = 200,
):
    profile = profile or {
        "id": "twitch-123",
        "login": "twitch-user",
        "display_name": "Twitch User",
        "profile_image_url": "https://static-cdn.jtvnw.net/avatar.png",
    }

    def handler(method, url, kwargs):
        if method == "GET" and "/helix/users" in url:
            if profile_status != 200:
                return FakeResponse(profile_status, json_data={"error": "boom"})
            return FakeResponse(json_data={"data": [profile]})
        return FakeResponse(
            json_data={
                "access_token": access_token,
                "refresh_token": refresh_token,
                "expires_in": 3600,
                "scope": ["user:read:chat", "user:write:chat"],
                "token_type": "bearer",
            }
        )

    return TwitchAuthService(
        event_publisher=event_publisher,
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/twitch/callback",
        session=FakeSession(handler),
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_handle_callback_persists_platform_token_and_event(
    create_user, kafka_event_publisher
):
    user_id = create_user()
    service = _make_service("access-1", "refresh-1", kafka_event_publisher)

    async with get_db_session() as db_sess:
        result = await service.connect(user_id, "auth-code", db_sess)
        await db_sess.commit()

    assert result.user_id == user_id
    assert result.platform == ModeratorPlatform.TWITCH
    assert result.platform_user_id == "twitch-123"
    assert result.platform_login == "twitch-user"
    assert result.scopes == ["user:read:chat", "user:write:chat"]

    async with get_db_session() as db_sess:
        stored = await db_sess.scalar(
            sa.select(PlatformToken).where(PlatformToken.user_id == user_id)
        )
        outbox = await db_sess.scalar(
            sa.select(EventOutbox).where(EventOutbox.topic == KAFKA_TWITCH_EVENTS_TOPIC)
        )

    assert stored is not None
    assert stored.token == "access-1"
    assert stored.refresh_token == "refresh-1"
    assert stored.platform_user_id == "twitch-123"
    assert stored.platform_login == "twitch-user"

    assert outbox is not None
    event = parse_twitch_subscription_event(outbox.payload)
    assert event.platform_token_id == result.id


@pytest.mark.asyncio(loop_scope="session")
async def test_handle_callback_updates_existing_platform_token(
    create_user, kafka_event_publisher
):
    user_id = create_user()
    first_service = _make_service("access-1", "refresh-1", kafka_event_publisher)

    async with get_db_session() as db_sess:
        first = await first_service.connect(user_id, "code-1", db_sess)
        await db_sess.commit()

    second_service = _make_service("access-2", "refresh-2", kafka_event_publisher)
    async with get_db_session() as db_sess:
        second = await second_service.connect(user_id, "code-2", db_sess)
        await db_sess.commit()

    assert second.id == first.id
    async with get_db_session() as db_sess:
        tokens = (
            await db_sess.scalars(
                sa.select(PlatformToken).where(
                    PlatformToken.user_id == user_id,
                    PlatformToken.platform == ModeratorPlatform.TWITCH,
                )
            )
        ).all()

    assert len(tokens) == 1
    assert tokens[0].token == "access-2"
    assert tokens[0].refresh_token == "refresh-2"


@pytest.mark.asyncio(loop_scope="session")
async def test_connect_does_not_persist_token_when_profile_fetch_fails(
    create_user, kafka_event_publisher
):
    user_id = create_user()
    service = _make_service(
        "access-1",
        "refresh-1",
        kafka_event_publisher,
        profile_status=500,
    )

    with pytest.raises(TwitchAuthException):
        async with get_db_session() as db_sess:
            await service.connect(user_id, "auth-code", db_sess)

    async with get_db_session() as db_sess:
        stored = await db_sess.scalar(
            sa.select(PlatformToken).where(PlatformToken.user_id == user_id)
        )

    assert stored is None


@pytest.mark.asyncio(loop_scope="session")
async def test_fetch_profile_returns_defaults_for_optional_fields(
    kafka_event_publisher,
):
    service = _make_service(
        "access-1",
        "refresh-1",
        kafka_event_publisher,
        profile={
            "id": "twitch-123",
            "login": "twitch-user",
            "display_name": "Twitch User",
        },
    )

    profile = await service.fetch_profile("access-1")

    assert profile.id == "twitch-123"
    assert profile.login == "twitch-user"
    assert profile.display_name == "Twitch User"
    assert profile.profile_image_url is None


@pytest.mark.asyncio(loop_scope="session")
async def test_exchange_code_rejects_error_response(kafka_event_publisher):
    def handler(method, url, kwargs):
        return FakeResponse(400, json_data={"message": "Invalid code"})

    service = TwitchAuthService(
        event_publisher=kafka_event_publisher,
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/twitch/callback",
        session=FakeSession(handler),
    )

    with pytest.raises(TwitchAuthException):
        await service.exchange_code("bad-code")
