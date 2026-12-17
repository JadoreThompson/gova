import pytest_asyncio
import sqlalchemy as sa

from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from core.db.session import get_db_session
from event.model import EventOutbox

from .consumer_util import DLQ_TOPIC, RETRY_TOPIC


@pytest_asyncio.fixture(loop_scope="session", autouse=True)
async def _clear_retry_outbox():
    """Action events are never polled in tests; drop them afterwards so tests
    asserting on the outbox see only their own events."""
    yield
    async with get_db_session() as db_sess:
        await db_sess.execute(
            sa.delete(EventOutbox).where(
                EventOutbox.topic.in_(
                    [KAFKA_MODERATOR_ACTIONS_TOPIC, RETRY_TOPIC, DLQ_TOPIC]
                )
            )
        )
