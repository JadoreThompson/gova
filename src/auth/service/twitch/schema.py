from dataclasses import dataclass, field


@dataclass(frozen=True)
class TwitchChatSubscription:
    broadcaster_user_id: str
    subscription_id: str | None = None
    created: bool = True
    data: dict = field(default_factory=dict)


@dataclass(frozen=True)
class _CancelTarget:
    event_type: str
    subscription_id: str | None = None
    broadcaster_user_id: str | None = None
