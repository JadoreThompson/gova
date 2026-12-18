from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import depends_jwt, get_discord_connection_service
from core.db.session import get_db_session_dep
from core.schema import PaginatedResponse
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


@router.get("/guilds", response_model=PaginatedResponse[DiscordGuildResponse])
async def get_discord_guilds(
    search: str | None = Query(default=None),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: DiscordConnectionService = Depends(get_discord_connection_service),
):
    guilds, has_next = await service.get_guilds(
        jwt.sub,
        db_sess,
        search=search,
        page=page,
        limit=limit,
    )
    return PaginatedResponse[DiscordGuildResponse](
        page=page,
        size=len(guilds),
        has_next=has_next,
        data=guilds,
    )
