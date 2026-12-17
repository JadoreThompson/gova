from datetime import timedelta

from auth.model import PlatformToken
from auth.service.discord.auth import DiscordAuthService
from core.db.session import get_db_session
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform
from tests.twitch.aiohttp_fake import FakeSession


async def create_discord_token(user_id, **overrides) -> PlatformToken:
    values = {
        "user_id": user_id,
        "platform": ModeratorPlatform.DISCORD,
        "token": "access-1",
        "refresh_token": "refresh-1",
        "platform_user_id": "123456789",
        "platform_login": "discord-user",
        "scopes": ["identify", "guilds"],
        "expires_at": get_datetime() + timedelta(hours=1),
    }
    values.update(overrides)
    async with get_db_session() as db_sess:
        token = PlatformToken(**values)
        db_sess.add(token)
        await db_sess.flush()
        await db_sess.refresh(token)
        return token


def make_discord_service(handler) -> DiscordAuthService:
    return DiscordAuthService(
        client_id="test-client-id",
        client_secret="test-client-secret",
        redirect_uri="https://example.com/auth/discord/oauth?type=user",
        bot_redirect_uri="https://example.com/auth/discord/oauth?type=bot",
        session=FakeSession(handler),
    )
