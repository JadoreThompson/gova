import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa

from api.app import app
from api.deps import depends_jwt
from auth.event import DiscordConnectionRemovedEvent
from auth.model import PlatformToken
from config import KAFKA_DISCORD_EVENTS_TOPIC
from core.db.session import get_db_session
from event.model import EventOutbox
from moderator.enums import ModeratorPlatform
from security.jwt.schema import JWTPayload
from tests.platform.discord.util import create_discord_token


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def cleanup_discord_outbox():
    async def cleanup() -> None:
        async with get_db_session() as db_sess:
            await db_sess.execute(
                sa.delete(EventOutbox).where(
                    EventOutbox.topic == KAFKA_DISCORD_EVENTS_TOPIC
                )
            )
            await db_sess.commit()

    await cleanup()
    yield
    await cleanup()


@pytest.fixture
def override_jwt():
    def _apply(user_id):
        app.dependency_overrides[depends_jwt] = lambda: JWTPayload(
            sub=user_id, em="discord@example.com", exp=9999999999
        )

    try:
        yield _apply
    finally:
        app.dependency_overrides.pop(depends_jwt, None)


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_discord_connection_removes_token_and_emits_event(
    create_user, override_jwt
):
    user_id = create_user()
    token = await create_discord_token(user_id)
    override_jwt(user_id)

    async with _client() as client:
        response = await client.delete("/api/v1/discord/me")

    assert response.status_code == 204
    async with get_db_session() as db_sess:
        stored = await db_sess.get(PlatformToken, token.id)
        outbox = await db_sess.scalar(
            sa.select(EventOutbox).where(
                EventOutbox.topic == KAFKA_DISCORD_EVENTS_TOPIC
            )
        )
    assert stored is None
    assert outbox is not None
    event = DiscordConnectionRemovedEvent.model_validate_json(outbox.payload)
    assert event.user_id == user_id
    assert event.platform_token_id == token.id
    assert event.platform_user_id == "123456789"
    assert event.platform_login == "discord-user"


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_discord_connection_keeps_other_platform_token(
    create_user, override_jwt
):
    user_id = create_user()
    discord_token = await create_discord_token(user_id)
    async with get_db_session() as db_sess:
        twitch_token = PlatformToken(
            user_id=user_id,
            platform=ModeratorPlatform.TWITCH,
            token="twitch-access",
        )
        db_sess.add(twitch_token)
        await db_sess.flush()
        twitch_id = twitch_token.id
        await db_sess.commit()
    override_jwt(user_id)

    async with _client() as client:
        response = await client.delete("/api/v1/discord/me")

    assert response.status_code == 204
    async with get_db_session() as db_sess:
        assert await db_sess.get(PlatformToken, discord_token.id) is None
        assert await db_sess.get(PlatformToken, twitch_id) is not None


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_discord_connection_returns_404_when_not_connected(
    create_user, override_jwt
):
    user_id = create_user()
    override_jwt(user_id)

    async with _client() as client:
        response = await client.delete("/api/v1/discord/me")

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Discord account is not connected",
        "code": "PLATFORM_NOT_CONNECTED",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_delete_discord_connection_requires_authentication():
    async with _client() as client:
        response = await client.delete("/api/v1/discord/me")

    assert response.status_code == 401
