import uuid

from pydantic import BaseModel, Field


class RegisterModeratorRequest(BaseModel):
    moderator_id: uuid.UUID


class DiscordWorkerStatus(BaseModel):
    shard_id: int | None
    guild_count: int = Field(ge=0)
