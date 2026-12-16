from redis.asyncio import Redis

from config import (
    REDIS_DB,
    REDIS_HOST,
    REDIS_PASSWORD,
    REDIS_PORT,
    REDIS_USERNAME,
)


class RedisClientFactory:
    _client: Redis | None = None

    @classmethod
    def create(cls) -> Redis:
        if cls._client is not None:
            return cls._client
        cls._client = Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            username=REDIS_USERNAME or None,
            password=REDIS_PASSWORD or None,
            db=REDIS_DB,
            decode_responses=True,
        )
        return cls._client
