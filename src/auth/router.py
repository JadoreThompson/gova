from fastapi import APIRouter, Cookie, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import (
    depends_jwt,
    get_auth_service,
    get_discord_auth_service,
    get_twitch_auth_service,
)
from config import (
    EMAIL_VERIFICATION_RESEND_LIMIT,
    EMAIL_VERIFICATION_RESEND_WINDOW_SECS,
    JWT_COOKIE_ALIAS,
)
from core.db.session import get_db_session_dep
from core.rate_limit import (
    IncludedRouterRateLimiter,
    create_redis_rate_limiter,
    email_request_identifier,
)
from core.redis.client import RedisClientFactory
from security.jwt.schema import JWTPayload
from .exception import InvalidCredentialsException, TwitchAuthException
from .schema import (
    DiscordBotOAuthCallbackRequest,
    DiscordOAuthCallbackRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TwitchOAuthUrlResponse,
    VerifyEmailRequest,
)
from .service.auth import AuthService
from .service.discord.auth import DiscordAuthService
from .service.twitch.auth import TwitchAuthService
from user.schema import UserResponse

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=UserResponse,
)
async def register(
    body: RegisterRequest,
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: AuthService = Depends(get_auth_service),
):
    return await service.register(body, db_sess)


@router.post(
    "/resend-verification",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[
        Depends(
            IncludedRouterRateLimiter(
                limiter=create_redis_rate_limiter(
                    redis=RedisClientFactory.create(),
                    limit=EMAIL_VERIFICATION_RESEND_LIMIT,
                    window_secs=EMAIL_VERIFICATION_RESEND_WINDOW_SECS,
                    key_prefix="rate_limit:resend_verification:",
                ),
                identifier=email_request_identifier,
            )
        )
    ],
)
async def resend_verification(
    body: ResendVerificationRequest,
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: AuthService = Depends(get_auth_service),
):
    await service.resend_verification(body, db_sess)


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT)
async def verify_email(
    body: VerifyEmailRequest,
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: AuthService = Depends(get_auth_service),
):
    await service.verify_email(body, db_sess)


@router.post("/login")
async def login(
    body: LoginRequest,
    response: Response,
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: AuthService = Depends(get_auth_service),
):
    await service.login(body, db_sess, response)
    response.status_code = 204
    return response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    token: str | None = Cookie(default=None, alias=JWT_COOKIE_ALIAS),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: AuthService = Depends(get_auth_service),
):
    if token is None:
        raise InvalidCredentialsException()

    await service.logout(token, db_sess, response)


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    body: ForgotPasswordRequest,
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: AuthService = Depends(get_auth_service),
):
    await service.forgot_password(body, db_sess)


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    body: ResetPasswordRequest,
    token: str = Query(..., min_length=1),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: AuthService = Depends(get_auth_service),
):
    await service.reset_password(token, body, db_sess)


@router.get("/twitch/oauth/url", response_model=TwitchOAuthUrlResponse)
async def twitch_oauth_url(
    jwt: JWTPayload = Depends(depends_jwt),
    service: TwitchAuthService = Depends(get_twitch_auth_service),
):
    state = str(jwt.sub)
    return TwitchOAuthUrlResponse(
        url=service.build_authorize_url(state=state),
        state=state,
    )


@router.get("/twitch/oauth/callback", status_code=status.HTTP_204_NO_CONTENT)
async def twitch_oauth_callback(
    code: str,
    state: str,
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: TwitchAuthService = Depends(get_twitch_auth_service),
):
    # TODO: Validate state parameter
    await service.connect(jwt.sub, code, db_sess)


@router.post("/discord/oauth", status_code=status.HTTP_204_NO_CONTENT)
async def discord_oauth_callback(
    body: DiscordOAuthCallbackRequest,
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: DiscordAuthService = Depends(get_discord_auth_service),
):
    await service.handle_callback(body.code, jwt.sub, db_sess)


@router.post("/discord/oauth/bot", status_code=status.HTTP_204_NO_CONTENT)
async def discord_oauth_bot_callback(
    body: DiscordBotOAuthCallbackRequest,
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: DiscordAuthService = Depends(get_discord_auth_service),
):
    await service.handle_bot_callback(
        body.code, jwt.sub, db_sess, guild_id=body.guild_id
    )
