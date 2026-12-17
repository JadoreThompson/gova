from fastapi import APIRouter

from platform.twitch.router import router as twitch_router

router = APIRouter()
router.include_router(twitch_router)
