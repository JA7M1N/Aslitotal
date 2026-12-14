"""arq worker entrypoint: `arq worker.main.WorkerSettings`."""

from typing import Any, ClassVar

from arq.connections import RedisSettings

from worker.config import get_config
from worker.jobs_sources import refresh_golden_prices


async def ping(ctx: dict[str, Any]) -> str:
    """Trivial job used to check the queue end to end."""
    return "pong"


class WorkerSettings:
    functions: ClassVar[list[Any]] = [ping, refresh_golden_prices]
    redis_settings = RedisSettings.from_dsn(get_config().redis_url)
    max_jobs = 10
