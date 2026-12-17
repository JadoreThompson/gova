from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import depends_jwt, get_discord_connection_service
from core.db.session import get_db_session_dep
from platform.discord.schema import DiscordGuildResponse, DiscordMeResponse
from platform.discord.service import DiscordConnectionService
from security.jwt.schema import JWTPayload

router = APIRouter(prefix="/api/v1/discord", tags=["Discord"])


@router.get("/me", response_model=DiscordMeResponse)
async def get_discord_me(
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: DiscordConnectionService = Depends(get_discord_connection_service),
):
    return await service.get_me(jwt.sub, db_sess)


@router.get("/guilds", response_model=list[DiscordGuildResponse])
async def get_discord_guilds(
    search: str | None = Query(default=None),
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: DiscordConnectionService = Depends(get_discord_connection_service),
):
    return await service.get_guilds(
        jwt.sub,
        db_sess,
        search=search,
    )
