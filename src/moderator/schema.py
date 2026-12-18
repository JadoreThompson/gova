from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from moderator.enums import (
    ModeratorActionAuditEvent,
    ModeratorActionStatus,
    ModeratorPlatform,
    ModeratorStatus,
)
from moderator.model import Moderator, ModeratorAction, ModeratorActionAuditLog


class ModeratorCreate(BaseModel):
    platform: ModeratorPlatform
    platform_community_id: str = Field(min_length=1)
    community_policy: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=3)
    name: str = Field(min_length=1)
    action_config: dict[str, dict] = Field(default_factory=dict)


class ModeratorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    action_config: dict[str, dict] | None = None


class ModeratorPolicyUpdate(BaseModel):
    community_policy: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=3)


class ModeratorResponse(BaseModel):
    id: uuid.UUID
    platform: ModeratorPlatform
    platform_community_id: str
    community_policy: str
    name: str
    action_config: dict[str, dict]
    status: ModeratorStatus
    created_at: datetime

    @classmethod
    def from_model(cls, moderator: Moderator) -> "ModeratorResponse":
        return cls(
            id=moderator.id,
            platform=moderator.platform,
            platform_community_id=moderator.platform_community_id,
            community_policy=moderator.community_policy,
            name=moderator.name,
            action_config=moderator.action_config,
            status=moderator.status,
            created_at=moderator.created_at,
        )


class ModeratorActionResponse(BaseModel):
    id: uuid.UUID
    moderator_id: uuid.UUID
    platform: ModeratorPlatform
    type: str
    params: dict
    context: dict
    status: ModeratorActionStatus
    requires_approval: bool
    requester: str
    attempts: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(cls, action: ModeratorAction) -> "ModeratorActionResponse":
        return cls(
            id=action.id,
            moderator_id=action.moderator_id,
            platform=action.platform,
            type=action.type,
            params=action.params,
            context=action.context,
            status=action.status,
            requires_approval=action.requires_approval,
            requester=action.requester,
            attempts=action.attempts,
            created_at=action.created_at,
            updated_at=action.updated_at,
        )


class ModeratorActionAuditLogCreate(BaseModel):
    action_id: uuid.UUID
    moderator_id: uuid.UUID
    event: ModeratorActionAuditEvent
    requester: str
    attempt: int | None = None
    detail: str | None = None


class ModeratorActionAuditLogResponse(BaseModel):
    id: uuid.UUID
    action_id: uuid.UUID
    event: ModeratorActionAuditEvent
    requester: str
    attempt: int | None
    detail: str | None
    created_at: datetime

    @classmethod
    def from_model(
        cls, log: ModeratorActionAuditLog
    ) -> "ModeratorActionAuditLogResponse":
        return cls(
            id=log.id,
            action_id=log.action_id,
            event=log.event,
            requester=log.requester,
            attempt=log.attempt,
            detail=log.detail,
            created_at=log.created_at,
        )


class ModeratorActionDetailResponse(ModeratorActionResponse):
    audit_logs: list[ModeratorActionAuditLogResponse] = Field(default_factory=list)


class ModeratorActionDecision(BaseModel):
    action_id: uuid.UUID


class ModeratorActionStatsResponse(BaseModel):
    """Action counts for a moderator, grouped by status and action type."""

    total: int
    by_status: dict[str, int]
    by_type: dict[str, int]


class ModeratorActionDailyStatsResponse(BaseModel):
    """One day's action counts, broken down by status."""

    date: date
    total: int
    by_status: dict[str, int]
