from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import BaseModel

from event.dlq import DeadLetterRouter


class _Event(BaseModel):
    value: int = 1


def _router(max_attempts: int = 3):
    publisher = MagicMock()
    publisher.publish = AsyncMock()
    return publisher, DeadLetterRouter(
        publisher, retry_topic="retry", dlq_topic="dlq", max_attempts=max_attempts
    )


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("attempts", [0, 1, 2])
async def test_route_publishes_to_retry_topic_while_attempts_remain(attempts):
    publisher, router = _router()
    event, db_sess = _Event(), MagicMock()

    dead = await router.route(event, attempts, db_sess)

    assert dead is False
    publisher.publish.assert_awaited_once_with(event, "retry", db_sess)


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("attempts", [3, 4])
async def test_route_dead_letters_once_attempts_are_exhausted(attempts):
    publisher, router = _router()
    event, db_sess = _Event(), MagicMock()

    dead = await router.route(event, attempts, db_sess)

    assert dead is True
    publisher.publish.assert_awaited_once_with(event, "dlq", db_sess)


def test_rejects_non_positive_max_attempts():
    with pytest.raises(ValueError):
        _router(max_attempts=0)
