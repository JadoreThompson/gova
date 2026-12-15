from urllib.parse import urlparse

import pytest

from auth.service.twitch.eventsub import TwitchEventSubService
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession


@pytest.mark.asyncio(loop_scope="session")
async def test_ensure_conduit_creates_when_missing():
    requests = []

    def handler(method, url, kwargs):
        path = urlparse(url).path
        if method == "GET":
            requests.append(("GET", path))
            return FakeResponse(json_data={"data": []})
        requests.append(("POST", path, kwargs.get("json")))
        return FakeResponse(json_data={"data": [{"id": "new-conduit"}]})

    service = TwitchEventSubService(
        app_token="app-token",
        bot_id="bot-id",
        client_id="client-id",
        session=FakeSession(handler),
    )

    result = await service.ensure_conduit()

    assert result == "new-conduit"
    assert service.conduit_id == "new-conduit"
    assert [item[:2] for item in requests] == [
        ("GET", "/helix/eventsub/conduits"),
        ("POST", "/helix/eventsub/conduits"),
    ]
    assert requests[1][2] == {"shard_count": 1}
