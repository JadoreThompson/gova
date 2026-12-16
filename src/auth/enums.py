from enum import Enum


class TwitchSubscriptionStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PasswordResetPurpose(str, Enum):
    FORGOT_PASSWORD = "forgot_password"


class AuthErrorCode(str, Enum):
    EMAIL_NOT_VERIFIED = "EMAIL_NOT_VERIFIED"
