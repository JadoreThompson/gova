import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from auth.enums import TwitchSubscriptionStatus
from core.db.model import Base
from core.db.util import datetime_tz, uuid_pk
from lib.util import get_datetime
from moderator.enums import ModeratorPlatform


class PlatformToken(Base):
    __tablename__ = "platform_tokens"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    platform: Mapped[ModeratorPlatform] = mapped_column(sa.String, nullable=False)
    token: Mapped[str] = mapped_column(sa.Text, nullable=False)
    refresh_token: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    platform_user_id: Mapped[str | None] = mapped_column(sa.String, nullable=True)
    platform_login: Mapped[str | None] = mapped_column(sa.String, nullable=True)
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = datetime_tz()
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        default=get_datetime,
        onupdate=get_datetime,
    )

    @property
    def access_token(self) -> str:
        return self.token

    @access_token.setter
    def access_token(self, value: str) -> None:
        self.token = value


class DiscordBotAuthorization(Base):
    __tablename__ = "discord_bot_authorizations"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    guild_id: Mapped[str | None] = mapped_column(sa.String, nullable=True)
    token: Mapped[str] = mapped_column(sa.Text, nullable=False)
    refresh_token: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    scopes: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    expires_at: Mapped[datetime | None] = mapped_column(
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
        sa.UniqueConstraint(
            "user_id",
            name="uq_discord_bot_authorizations_user_id",
        ),
    )


class TwitchSubscription(Base):
    __tablename__ = "twitch_subscriptions"

    id: Mapped[uuid.UUID] = uuid_pk()
    platform_token_id: Mapped[uuid.UUID] = mapped_column(
        sa.UUID(as_uuid=True),
        sa.ForeignKey("platform_tokens.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(sa.String, nullable=False)
    status: Mapped[TwitchSubscriptionStatus] = mapped_column(sa.String, nullable=False)
    broadcaster_user_id: Mapped[str | None] = mapped_column(sa.String, nullable=True)
    subscription_id: Mapped[str | None] = mapped_column(sa.String, nullable=True)
    error: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    created_at: Mapped[datetime] = datetime_tz()
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        default=get_datetime,
        onupdate=get_datetime,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        sa.DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        sa.UniqueConstraint(
            "platform_token_id",
            "event_type",
            name="uq_twitch_subscriptions_platform_token_id_event_type",
        ),
    )
