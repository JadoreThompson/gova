import asyncio
import json
import logging

import discord
from redis.asyncio import Redis

from config import REDIS_DISCORD_WORKER_KEY_PREFIX
from moderator.worker.schema import DiscordWorkerStatus


class DiscordWorkerStatusReporter:
    """
    Periodically publishes the discord worker's shard and guild count to redis
    under ``<prefix><worker_id>``.
    """

    def __init__(
        self,
        client: discord.AutoShardedClient,
        interval: int,
        redis_client: Redis,
        worker_id: str,
        prefix: str = REDIS_DISCORD_WORKER_KEY_PREFIX,
    ) -> None:
        self._client = client
        self._interval = interval
        self._redis_client = redis_client
        self._worker_id = worker_id
        self._key = f"{prefix}{worker_id}"
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def key(self) -> str:
        return self._key

    async def run(self) -> None:
        while not self._client.is_closed():
            try:
                await self.publish()
            except Exception:
                self._logger.exception(
                    "Failed to publish status for discord worker '%s'", self._worker_id
                )
            await asyncio.sleep(self._interval)

    async def publish(self) -> None:
        status = DiscordWorkerStatus(
            shard_id=self._client.shard_id,
            guild_count=len(self._client.guilds),
        )
        await self._redis_client.set(self._key, json.dumps(status.model_dump()), ex=self._inteval)
