from auth.service.twitch.subscription_consumer import TwitchSubscriptionConsumer

TwitchTokenConsumer = TwitchSubscriptionConsumer
TwitchEventConsumer = TwitchSubscriptionConsumer

__all__ = [
    "TwitchSubscriptionConsumer",
    "TwitchTokenConsumer",
    "TwitchEventConsumer",
]
