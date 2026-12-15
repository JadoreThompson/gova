from auth.event import (
    TwitchEventType,
    TwitchSubscriptionCancelRequestedEvent,
    TwitchSubscriptionEvent,
    TwitchSubscriptionRequestedEvent,
    parse_twitch_subscription_event,
)

PlatformTokenPersistedEvent = TwitchSubscriptionRequestedEvent
TwitchTokenPersistedEvent = TwitchSubscriptionRequestedEvent

TwitchEventUnion = TwitchSubscriptionEvent


def parse_twitch_event(payload: bytes | str) -> TwitchSubscriptionEvent:
    return parse_twitch_subscription_event(payload)
