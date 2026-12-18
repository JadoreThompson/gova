from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import (
    depends_jwt,
    get_platform_connection_service,
    get_twitch_connection_service,
)
from core.db.session import get_db_session_dep
from moderator.enums import ModeratorPlatform
from security.jwt.schema import JWTPayload
from platform.service import PlatformConnectionService
from platform.twitch.schema import TwitchMeResponse
from platform.twitch.service import TwitchConnectionService

router = APIRouter(prefix="/api/v1/twitch", tags=["Twitch"])


@router.get("/me", response_model=TwitchMeResponse)
async def get_twitch_me(
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: TwitchConnectionService = Depends(get_twitch_connection_service),
):
    return await service.get_me(jwt.sub, db_sess)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_twitch_connection(
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: PlatformConnectionService = Depends(get_platform_connection_service),
):
    await service.disconnect(jwt.sub, ModeratorPlatform.TWITCH, db_sess)
