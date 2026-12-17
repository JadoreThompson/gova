from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from auth.schema import TwitchUserResponse


class TwitchMeResponse(BaseModel):
    id: str
    display_name: str
    created_at: datetime

    @classmethod
    def from_profile(cls, profile: TwitchUserResponse) -> "TwitchMeResponse":
        return cls(
            id=profile.id,
            display_name=profile.display_name,
            created_at=profile.created_at,
        )
