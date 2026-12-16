from urllib.parse import urlparse

import pytest

from auth.service.twitch.eventsub import TwitchEventSubService
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession


@pytest.mark.asyncio(loop_scope="session")
async def test_subscribe_chat_message_uses_configured_conduit_id():
    requests = []

    def handler(method, url, kwargs):
        path = urlparse(url).path
        if path == "/helix/users":
            requests.append((method, path))
            return FakeResponse(json_data={"data": [{"id": "broadcaster-1"}]})
        requests.append((method, path, kwargs.get("json")))
        return FakeResponse(json_data={"data": [{"id": "subscription-1"}]})

    service = TwitchEventSubService(
        conduit_id="configured-conduit",
        app_token="app-token",
        bot_id="bot-id",
        client_id="client-id",
        session=FakeSession(handler),
    )

    result = await service.subscribe_chat_message("user-token")

    assert result.broadcaster_user_id == "broadcaster-1"
    assert result.subscription_id == "subscription-1"
    assert result.created is True
    assert requests == [
        ("GET", "/helix/users"),
        (
            "POST",
            "/helix/eventsub/subscriptions",
            {
                "type": "channel.chat.message",
                "version": "1",
                "condition": {
                    "broadcaster_user_id": "broadcaster-1",
                    "user_id": "bot-id",
                },
                "transport": {
                    "method": "conduit",
                    "conduit_id": "configured-conduit",
                },
            },
        ),
    ]
