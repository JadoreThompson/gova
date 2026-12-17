import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB

from core.db.model import Base
from core.db.util import datetime_tz, uuid_pk
from moderator.enums import ModeratorPlatform, ModeratorStatus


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


# Ensure action models are registered on Base.metadata when moderator models are
# imported (Alembic autogenerate and the test harness rely on this).
from moderator.action.model import ModeratorAction, ModeratorActionAudit  # noqa: E402,F401
