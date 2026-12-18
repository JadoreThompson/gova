from typing import Type, TypeVar, cast

from argon2 import PasswordHasher
from fastapi import Depends, Request
from redis.asyncio import Redis

from lib.util import use_application_platform_package

use_application_platform_package()

from auth.service.auth import AuthService
from auth.service.discord.auth import DiscordAuthService
from auth.service.twitch.auth import TwitchAuthService
from config import JWT_COOKIE_ALIAS
from core.email.base import EmailService
from core.email.factory import create_email_service
from core.redis.client import RedisClientFactory
from event.publisher import AIOKafkaEventPublisher, EventPublisher
from moderator.service.action import ModeratorActionService
from moderator.service.audit import ModeratorActionAuditService
from moderator.service.moderator import ModeratorService
from platform.discord.service import DiscordConnectionService
from platform.service import PlatformConnectionService
from platform.token import PlatformTokenService
from platform.twitch.service import TwitchConnectionService
from security.jwt.exception import JwtException
from security.jwt.schema import JWTPayload
from security.jwt.service import JWTService
from user.service import UserService

V = TypeVar("V")

_REGISTRY: dict[Type, object] = {}


def _get_or_create_object(cls: Type[V], *args, **kwargs) -> V:
    if cls not in _REGISTRY:
        _REGISTRY[cls] = cls(*args, **kwargs)

    return cast(V, _REGISTRY[cls])


def get_user_service() -> UserService:
    return _get_or_create_object(UserService, _get_or_create_object(PasswordHasher))


def get_event_publisher() -> EventPublisher:
    return _get_or_create_object(AIOKafkaEventPublisher)


def get_moderator_service(
    event_publisher: EventPublisher = Depends(get_event_publisher),
) -> ModeratorService:
    return _get_or_create_object(ModeratorService, event_publisher)


def get_moderator_action_audit_service() -> ModeratorActionAuditService:
    return _get_or_create_object(ModeratorActionAuditService)


def get_moderator_action_service(
    moderator_service: ModeratorService = Depends(get_moderator_service),
    audit_service: ModeratorActionAuditService = Depends(
        get_moderator_action_audit_service
    ),
    event_publisher: EventPublisher = Depends(get_event_publisher),
) -> ModeratorActionService:
    return _get_or_create_object(
        ModeratorActionService, moderator_service, audit_service, event_publisher
    )


def get_jwt_service() -> JWTService:
    return _get_or_create_object(JWTService)


def get_email_service() -> EmailService:
    return _get_or_create_object(create_email_service)


def get_redis_client() -> Redis:
    return RedisClientFactory.create()


def get_auth_service(
    user_service: UserService = Depends(get_user_service),
    jwt_service: JWTService = Depends(get_jwt_service),
    email_service: EmailService = Depends(get_email_service),
    redis_client: Redis = Depends(get_redis_client),
) -> AuthService:
    return _get_or_create_object(
        AuthService,
        user_service,
        jwt_service,
        email_service,
        redis_client,
    )


def get_twitch_auth_service(
    event_publisher: EventPublisher = Depends(get_event_publisher),
) -> TwitchAuthService:
    return _get_or_create_object(TwitchAuthService, event_publisher)


def get_discord_auth_service() -> DiscordAuthService:
    return _get_or_create_object(DiscordAuthService)


def get_platform_token_service() -> PlatformTokenService:
    return _get_or_create_object(PlatformTokenService)


def get_discord_connection_service(
    discord_auth: DiscordAuthService = Depends(get_discord_auth_service),
    token_service: PlatformTokenService = Depends(get_platform_token_service),
) -> DiscordConnectionService:
    return DiscordConnectionService(discord_auth, token_service)


def get_twitch_connection_service(
    twitch_auth: TwitchAuthService = Depends(get_twitch_auth_service),
    token_service: PlatformTokenService = Depends(get_platform_token_service),
) -> TwitchConnectionService:
    return TwitchConnectionService(twitch_auth, token_service)


def get_platform_connection_service(
    discord_service: DiscordConnectionService = Depends(
        get_discord_connection_service
    ),
    twitch_service: TwitchConnectionService = Depends(
        get_twitch_connection_service
    ),
    event_publisher: EventPublisher = Depends(get_event_publisher),
) -> PlatformConnectionService:
    return PlatformConnectionService(
        discord_service, twitch_service, event_publisher
    )


async def depends_jwt(req: Request) -> JWTPayload:
    token = req.cookies.get(JWT_COOKIE_ALIAS)
    if not token:
        raise JwtException("Authentication token is missing")

    return await get_jwt_service().validate_jwt(token)
