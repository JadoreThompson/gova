from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from moderator.action.enums import ActionPublicStatus, ActionStatus
from moderator.action.model import ModeratorAction


class ActionResponse(BaseModel):
    action_id: uuid.UUID
    moderator_id: uuid.UUID
    platform_user_id: str | None
    action_type: str
    action_params: dict[str, Any] | None
    context: dict[str, Any]
    status: ActionPublicStatus
    reason: str | None
    error_msg: str | None
    created_at: datetime
    updated_at: datetime
    executed_at: datetime | None

    @classmethod
    def from_model(cls, action: ModeratorAction) -> "ActionResponse":
        if action.status == ActionStatus.EXECUTING.value:
            status = ActionPublicStatus.APPROVED
        else:
            status = ActionPublicStatus(action.status)
        return cls(
            action_id=action.id,
            moderator_id=action.moderator_id,
            platform_user_id=action.platform_user_id,
            action_type=action.action_type,
            action_params=action.action_params,
            context=action.context,
            status=status,
            reason=action.reason,
            error_msg=action.error_msg,
            created_at=action.created_at,
            updated_at=action.updated_at,
            executed_at=action.executed_at,
        )


class PaginatedActionResponse(BaseModel):
    page: int
    size: int
    has_next: bool
    data: list[ActionResponse]


@dataclass(frozen=True)
class ActionExecutionClaim:
    """A single claimed execution attempt for a moderator action."""

    action_id: uuid.UUID
    moderator_id: uuid.UUID
    platform: str
    platform_user_id: str | None
    message_id: str | None
    action_type: str
    action_params: dict[str, Any]
    context: dict[str, Any]
    attempts: int
