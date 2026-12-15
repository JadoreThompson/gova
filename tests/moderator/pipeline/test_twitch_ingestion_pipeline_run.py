from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from moderator.pipeline.twitch import TwitchIngestionPipeline


class FakeTwitchClient:
    def __init__(self, conduits=None, created_id="created-conduit") -> None:
        self.conduits = conduits or []
        self.fetch_conduits = AsyncMock(return_value=self.conduits)
        self.create_conduit = AsyncMock(
            return_value=SimpleNamespace(id=created_id)
        )
        self.add_listener = MagicMock()
        self.start = AsyncMock()

    def listener_for(self, event: str):
        for call in self.add_listener.call_args_list:
            args, kwargs = call
            if kwargs.get("event") == event:
                return args[0]
        raise AssertionError(f"No listener registered for {event}")


def _build_pipeline(client, conduit_id=None, shard_count=2):
    event_publisher = MagicMock()
    event_publisher.publish_channel_message = AsyncMock()
    return TwitchIngestionPipeline(
        client=client,
        event_publisher=event_publisher,
        conduit_id=conduit_id,
        shard_count=shard_count,
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_run_creates_conduit_when_none_exist():
    client = FakeTwitchClient(conduits=[])
    pipeline = _build_pipeline(client, shard_count=3)

    await pipeline.run()

    client.fetch_conduits.assert_awaited_once_with()
    client.create_conduit.assert_awaited_once_with(3)
    client.add_listener.assert_called_once()
    assert client.listener_for("event_message") is not None
    client.start.assert_awaited_once_with(with_adapter=False)
    assert pipeline.conduit_id == "created-conduit"


@pytest.mark.asyncio(loop_scope="session")
async def test_run_uses_existing_conduit_when_id_not_provided():
    existing = SimpleNamespace(id="existing-conduit")
    client = FakeTwitchClient(conduits=[existing])
    pipeline = _build_pipeline(client)

    await pipeline.run()

    client.fetch_conduits.assert_awaited_once_with()
    client.create_conduit.assert_not_awaited()
    client.start.assert_awaited_once_with(with_adapter=False)
    assert pipeline.conduit_id == "existing-conduit"


@pytest.mark.asyncio(loop_scope="session")
async def test_run_uses_provided_conduit_without_api_lookup():
    client = FakeTwitchClient(conduits=[])
    pipeline = _build_pipeline(client, conduit_id="provided-conduit")

    await pipeline.run()

    client.fetch_conduits.assert_not_awaited()
    client.create_conduit.assert_not_awaited()
    client.start.assert_awaited_once_with(with_adapter=False)
    assert pipeline.conduit_id == "provided-conduit"


def test_pipeline_rejects_invalid_shard_count():
    with pytest.raises(ValueError):
        _build_pipeline(FakeTwitchClient(), shard_count=0)
