import httpx
import pytest

from auth.service.twitch.eventsub import TwitchEventSubService


@pytest.mark.asyncio(loop_scope="session")
async def test_ensure_conduit_creates_when_missing():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            requests.append(("GET", request.url.path))
            return httpx.Response(200, json={"data": []})
        requests.append(("POST", request.url.path, request.read().decode()))
        return httpx.Response(200, json={"data": [{"id": "new-conduit"}]})

    service = TwitchEventSubService(
        app_token="app-token",
        bot_id="bot-id",
        client_id="client-id",
        transport=httpx.MockTransport(handler),
    )

    result = await service.ensure_conduit()

    assert result == "new-conduit"
    assert service.conduit_id == "new-conduit"
    assert [item[:2] for item in requests] == [
        ("GET", "/helix/eventsub/conduits"),
        ("POST", "/helix/eventsub/conduits"),
    ]
