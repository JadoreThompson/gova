from __future__ import annotations

from pydantic import BaseModel

from moderator.enums import ModeratorPlatform


class UserConnectionResponse(BaseModel):
    platform: ModeratorPlatform
    platform_user_id: str
    avatar: str | None = None
    username: str
