from __future__ import annotations

from pydantic import BaseModel

from auth.schema import DiscordUserResponse


class DiscordMeResponse(BaseModel):
    id: str
    username: str
    avatar: str | None = None

    @classmethod
    def from_profile(
        cls,
        profile: DiscordUserResponse,
        *,
        avatar_url: str | None,
    ) -> "DiscordMeResponse":
        return cls(
            id=profile.id,
            username=profile.username,
            avatar=avatar_url,
        )


class DiscordGuildResponse(BaseModel):
    id: str
    name: str
    icon: str | None = None
    owner: bool
