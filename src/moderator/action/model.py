import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core.db.model import Base
from core.db.util import datetime_tz, uuid_pk
from lib.util import get_datetime
from moderator.action.enums import ActionStatus


class ModeratorAction(Base):
    __tablename__ = "moderator_actions"

    id: Mapped[uuid.UUID] = uuid_pk()
    moderator_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("moderators.id", ondelete="CASCADE"),
        nullable=False,
    )
    platform: Mapped[str] = mapped_column(sa.String, nullable=False)
    platform_user_id: Mapped[str | None] = mapped_column(sa.String, nullable=True)
    message_id: Mapped[str | None] = mapped_column(sa.String, nullable=True)
    action_type: Mapped[str] = mapped_column(sa.String, nullable=False)
    action_params: Mapped[dict] = mapped_column(JSONB, nullable=False)
    context: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        sa.String, nullable=False, default=ActionStatus.AWAITING_APPROVAL.value
    )
    reason: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    error_msg: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    execution_attempts: Mapped[int] = mapped_column(
        sa.Integer, nullable=False, default=0
    )
    execution_started_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    executed_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = datetime_tz()
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        default=get_datetime,
        onupdate=get_datetime,
    )

    __table_args__ = (
        sa.Index(
            "ix_moderator_actions_moderator_id_created_at",
            "moderator_id",
            "created_at",
        ),
        sa.Index("ix_moderator_actions_moderator_id_status", "moderator_id", "status"),
        sa.CheckConstraint(
            "execution_attempts >= 0",
            name="ck_moderator_actions_execution_attempts_non_negative",
        ),
    )


class ModeratorActionAudit(Base):
    __tablename__ = "moderator_action_audits"

    id: Mapped[uuid.UUID] = uuid_pk()
    action_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("moderator_actions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    moderator_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("moderators.id", ondelete="CASCADE"),
        nullable=False,
    )
    event: Mapped[str] = mapped_column(sa.String, nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    error_msg: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    created_at: Mapped[datetime] = datetime_tz()
