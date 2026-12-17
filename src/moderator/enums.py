from enum import Enum


class ModeratorPlatform(str, Enum):
    DISCORD = "discord"
    TWITCH = "twitch"
    YOUTUBE = "youtube"


class ModeratorStatus(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    UNAVAILABLE = "unavailable"


class ModeratorActionStatus(str, Enum):
    PENDING = "pending"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETE = "complete"
    FAILED = "failed"


class ModeratorActionAuditEvent(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"
    # The executor performed the operation on the platform.
    PERFORMED = "performed"
    # The executor found the operation had already been performed.
    ALREADY_PERFORMED = "already_performed"
    EXECUTION_FAILED = "execution_failed"
    # All execution attempts failed; the action was dead-lettered.
    FAILED = "failed"
