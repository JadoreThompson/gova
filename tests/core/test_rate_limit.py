import uuid

import pytest

from core.rate_limit import create_redis_rate_limiter


@pytest.mark.asyncio(loop_scope="session")
async def test_rate_limiter_uses_redis_as_backend(redis_client):
    prefix = f"test:rate_limit:{uuid.uuid4().hex}:"
    key = f"{prefix}user-1"

    first = create_redis_rate_limiter(
        redis=redis_client,
        limit=2,
        window_secs=60,
        key_prefix=prefix,
    )
    assert await first.try_acquire_async("user-1", blocking=False) is True
    assert await first.try_acquire_async("user-1", blocking=False) is True
    assert await first.try_acquire_async("user-1", blocking=False) is False

    assert await redis_client.exists(key) == 1
    assert await redis_client.ttl(key) > 0

    second = create_redis_rate_limiter(
        redis=redis_client,
        limit=2,
        window_secs=60,
        key_prefix=prefix,
    )
    assert await second.try_acquire_async("user-1", blocking=False) is False
    assert await second.try_acquire_async("user-2", blocking=False) is True

    await redis_client.delete(key, f"{prefix}user-2")


@pytest.mark.asyncio(loop_scope="session")
async def test_rate_limiter_window_expires_after_configured_duration(redis_client):
    prefix = f"test:rate_limit:{uuid.uuid4().hex}:"
    key = f"{prefix}user-1"
    limiter = create_redis_rate_limiter(
        redis=redis_client,
        limit=1,
        window_secs=86400,
        key_prefix=prefix,
    )

    assert await limiter.try_acquire_async("user-1", blocking=False) is True
    assert await limiter.try_acquire_async("user-1", blocking=False) is False
    ttl_ms = await redis_client.pttl(key)
    assert ttl_ms > 0

    await redis_client.delete(key)
