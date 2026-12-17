import uuid

from pydantic import BaseModel, Field

from lib.util import get_datetime


class BaseAction(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    timestamp: int = Field(default_factory=lambda: int(get_datetime().timestamp()))


# Requester recorded for actions emitted by the moderator runtime rather than
# by a user through the API.
SYSTEM_REQUESTER = "system"
