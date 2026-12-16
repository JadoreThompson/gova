from __future__ import annotations

import inspect

from fastapi import Request, Response
from fastapi_limiter.depends import RateLimiter
from pyrate_limiter import (
    BucketFactory,
    GCRA,
    Limiter,
    Rate,
    RateItem,
    RedisStateStore,
    StateBucket,
    WallClock,
)
from redis.asyncio import Redis


class IncludedRouterRateLimiter(RateLimiter):
    """RateLimiter that does not rely on flat ``app.routes``.

    fastapi-limiter 0.2.0 walks ``request.app.routes`` looking for a matching
    route's ``path``, but FastAPI >= 0.162 wraps included routers in
    ``_IncludedRouter`` objects without that attribute. Keying by the request
    path directly provides the same per-route isolation without the walk.
    """

    async def __call__(self, request: Request, response: Response):
        rate_key = await self.identifier(request)
        key = f"{rate_key}:{request.method}:{request.scope['path']}"
        success = await self.limiter.try_acquire_async(
            key, blocking=self.blocking
        )
        if not success:
            result = self.callback(request, response)
            if inspect.isawaitable(result):
                return await result
            return result


class RedisStateBucketFactory(BucketFactory):
    """Create one Redis-backed token bucket per limiter key."""

    def __init__(
        self,
        redis: Redis,
        rates: list[Rate],
        *,
        key_prefix: str,
    ) -> None:
        self._redis = redis
        self._rates = rates
        self._key_prefix = key_prefix
        self._clock = WallClock()

    def wrap_item(self, name: str, weight: int = 1) -> RateItem:
        return RateItem(
            name=name,
            timestamp=self._clock.now(),
            weight=weight,
        )

    def get(self, item: RateItem) -> StateBucket:
        store = RedisStateStore(
            self._redis,
            f"{self._key_prefix}{item.name}",
        )
        return StateBucket(
            self._rates,
            algorithm=GCRA(),
            store=store,
        )


def create_redis_rate_limiter(
    *,
    redis: Redis,
    limit: int,
    window_secs: int,
    key_prefix: str,
) -> Limiter:
    rate = Rate(limit, window_secs * 1000)
    return Limiter(
        RedisStateBucketFactory(
            redis,
            [rate],
            key_prefix=key_prefix,
        )
    )


async def email_request_identifier(request: Request) -> str:
    """Limit by email when present, falling back to the client IP."""

    try:
        payload = await request.json()
    except Exception:
        payload = None

    if isinstance(payload, dict):
        email = payload.get("email")
        if isinstance(email, str) and email.strip():
            return f"email:{email.strip().lower()}"

    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        ip = forwarded.split(",")[0].strip()
    elif request.client:
        ip = request.client.host
    else:
        ip = "127.0.0.1"
    return f"ip:{ip}"
