from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from auth.enums import PasswordResetPurpose, TwitchSubscriptionStatus
from auth.model import DiscordBotAuthorization, PlatformToken, TwitchSubscription
from moderator.enums import ModeratorPlatform


class LoginRequest(BaseModel):
    email: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=3)
    password: Annotated[
        str,
        StringConstraints(min_length=1),
    ] = Field(..., min_length=3)


class ForgotPasswordRequest(BaseModel):
    email: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=3)


class ResetPasswordRequest(BaseModel):
    password: Annotated[
        str,
        StringConstraints(min_length=1),
    ] = Field(..., min_length=3)
    confirm_password: Annotated[
        str,
        StringConstraints(min_length=1),
    ] = Field(..., min_length=3)

    @model_validator(mode="after")
    def passwords_match(self) -> "ResetPasswordRequest":
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class PasswordResetSession(BaseModel):
    user_id: uuid.UUID
    purpose: PasswordResetPurpose


class RegisterRequest(BaseModel):
    email: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=3)
    password: Annotated[
        str,
        StringConstraints(min_length=1),
    ] = Field(..., min_length=3)


class VerifyEmailRequest(BaseModel):
    code: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=1)


class ResendVerificationRequest(BaseModel):
    email: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=3)


class EmailVerificationSession(BaseModel):
    user_id: uuid.UUID


class TwitchOAuthUrlResponse(BaseModel):
    url: str
    state: str | None = None


class DiscordOAuthCallbackRequest(BaseModel):
    code: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=1)


class DiscordBotOAuthCallbackRequest(DiscordOAuthCallbackRequest):
    guild_id: Annotated[
        str,
        StringConstraints(min_length=1, strip_whitespace=True),
    ] = Field(..., min_length=1)


class TwitchTokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    expires_in: int
    scope: str | list[str] = ""
    token_type: str = "bearer"


class DiscordTokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    expires_in: int
    scope: str | list[str] = ""
    token_type: str = "Bearer"
    guild: dict | None = None


class TwitchUserResponse(BaseModel):
    id: str
    login: str
    display_name: str
    profile_image_url: str | None = None
    email: str | None = None
    broadcaster_type: str | None = None
    description: str | None = None
    type: str | None = None
    created_at: datetime | None = None


class DiscordUserResponse(BaseModel):
    id: str
    username: str
    discriminator: str | None = None
    global_name: str | None = None
    avatar: str | None = None


class DiscordBotAuthorizationResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    guild_id: str | None = None
    scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_model(
        cls, authorization: DiscordBotAuthorization
    ) -> "DiscordBotAuthorizationResponse":
        return cls(
            id=authorization.id,
            user_id=authorization.user_id,
            guild_id=authorization.guild_id,
            scopes=authorization.scopes or [],
            expires_at=authorization.expires_at,
            created_at=authorization.created_at,
            updated_at=authorization.updated_at,
        )


class PlatformTokenResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    platform: ModeratorPlatform
    platform_user_id: str | None = None
    platform_login: str | None = None
    scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    created_at: datetime

    @classmethod
    def from_model(cls, token: PlatformToken) -> "PlatformTokenResponse":
        return cls(
            id=token.id,
            user_id=token.user_id,
            platform=token.platform,
            platform_user_id=token.platform_user_id,
            platform_login=token.platform_login,
            scopes=token.scopes or [],
            expires_at=token.expires_at,
            created_at=token.created_at,
        )


class TwitchSubscriptionResponse(BaseModel):
    id: uuid.UUID
    platform_token_id: uuid.UUID
    event_type: str
    status: TwitchSubscriptionStatus
    broadcaster_user_id: str | None = None
    subscription_id: str | None = None
    error: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None

    @classmethod
    def from_model(
        cls, subscription: TwitchSubscription
    ) -> "TwitchSubscriptionResponse":
        return cls(
            id=subscription.id,
            platform_token_id=subscription.platform_token_id,
            event_type=subscription.event_type,
            status=subscription.status,
            broadcaster_user_id=subscription.broadcaster_user_id,
            subscription_id=subscription.subscription_id,
            error=subscription.error,
            created_at=subscription.created_at,
            updated_at=subscription.updated_at,
            completed_at=subscription.completed_at,
            cancelled_at=subscription.cancelled_at,
        )
