"""Enqueue background jobs (arq) from the API."""

from functools import lru_cache
from typing import Any, Protocol

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings

from app.config import get_settings


class JobQueue(Protocol):
    async def enqueue(self, function: str, *args: Any) -> None: ...


class ArqQueue:
    def __init__(self) -> None:
        self._pool: ArqRedis | None = None

    async def enqueue(self, function: str, *args: Any) -> None:
        if self._pool is None:
            self._pool = await create_pool(RedisSettings.from_dsn(get_settings().redis_url))
        await self._pool.enqueue_job(function, *args)


@lru_cache
def get_job_queue() -> JobQueue:
    return ArqQueue()
