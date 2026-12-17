import uuid

from pydantic import BaseModel, Field

from lib.util import get_datetime


class BaseAction(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    timestamp: int = Field(default_factory=lambda: int(get_datetime().timestamp()))
