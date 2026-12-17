from fastapi import APIRouter

from platform.discord.router import router as discord_router
from platform.twitch.router import router as twitch_router

router = APIRouter()
router.include_router(discord_router)
router.include_router(twitch_router)
