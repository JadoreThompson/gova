from core.redis.client import RedisClientFactory


def test_redis_client_factory_returns_singleton():
    first = RedisClientFactory.create()
    second = RedisClientFactory.create()

    assert first is second
