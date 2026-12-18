import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB

from core.db.model import Base
from core.db.util import datetime_tz, uuid_pk
from moderator.enums import (
    ModeratorActionAuditEvent,
    ModeratorActionStatus,
    ModeratorPlatform,
    ModeratorStatus,
)


class Moderator(Base):
    __tablename__ = "moderators"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    platform: Mapped[ModeratorPlatform] = mapped_column(sa.String, nullable=False)
    platform_community_id: Mapped[str] = mapped_column(sa.String, nullable=False)
    community_policy: Mapped[str] = mapped_column(sa.String, nullable=False)
    name: Mapped[str] = mapped_column(sa.String, nullable=False)
    action_config: Mapped[dict[str, dict]] = mapped_column(JSONB, nullable=False)
    status: Mapped[ModeratorStatus] = mapped_column(
        sa.String, default=ModeratorStatus.OFFLINE, nullable=False
    )
    created_at: Mapped[datetime] = datetime_tz()

    __table_args__ = (
        sa.UniqueConstraint(
            "platform",
            "platform_community_id",
            name="uq_moderators_platform_platform_community_id",
        ),
        sa.CheckConstraint(
            "length(trim(community_policy)) > 0",
            name="ck_moderators_community_policy_not_empty",
        ),
    )


class ModeratorAction(Base):
    """Persisted state of a moderator action.

    ``params`` holds the action model and ``context`` the execution context it
    was requested with, so an approved action can be re-requested as is.
    """

    __tablename__ = "moderator_actions"

    # The id of the action model, so redelivered events map to the same row.
    id: Mapped[uuid.UUID] = mapped_column(sa.UUID(as_uuid=True), primary_key=True)
    moderator_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("moderators.id", ondelete="CASCADE"),
        nullable=False,
    )
    platform: Mapped[ModeratorPlatform] = mapped_column(sa.String, nullable=False)
    type: Mapped[str] = mapped_column(sa.String, nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[ModeratorActionStatus] = mapped_column(
        sa.String, default=ModeratorActionStatus.PENDING, nullable=False
    )
    requires_approval: Mapped[bool] = mapped_column(sa.Boolean, nullable=False)
    requester: Mapped[str] = mapped_column(sa.String, nullable=False)
    attempts: Mapped[int] = mapped_column(sa.Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = datetime_tz()
    updated_at: Mapped[datetime] = datetime_tz()

    __table_args__ = (
        sa.Index(
            "ix_moderator_actions_moderator_id_created_at_status",
            "moderator_id",
            "created_at",
            "status",
        ),
    )


class ModeratorActionAuditLog(Base):
    """Append-only audit trail of what happened to a moderator action.

    Deliberately not linked to ``moderator_actions`` or ``users``: audit
    entries are written independently of action state, and ``requester`` is
    either a user id taken from an already validated JWT or ``"system"``.
    """

    __tablename__ = "moderator_action_audit_logs"

    id: Mapped[uuid.UUID] = uuid_pk()
    action_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True), nullable=False, index=True
    )
    moderator_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True), nullable=False
    )
    event: Mapped[ModeratorActionAuditEvent] = mapped_column(
        sa.String, nullable=False
    )
    requester: Mapped[str] = mapped_column(sa.String, nullable=False)
    attempt: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    detail: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    created_at: Mapped[datetime] = datetime_tz()
