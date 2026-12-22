"""Fixed-window rate limits in Redis."""

from __future__ import annotations

import logging
import time

from redis.asyncio import Redis

from app.errors import ApiError

log = logging.getLogger(__name__)


async def check_rate_limit(redis: Redis, bucket: str, subject: str, limit_per_min: int) -> None:
    """Raise 429 once `subject` exceeds `limit_per_min` calls in the current minute.
    If Redis is down the request is allowed (fail open) and the error is logged."""
    window = int(time.time() // 60)
    key = f"rl:{bucket}:{subject}:{window}"
    try:
        n = await redis.incr(key)
        if n == 1:
            await redis.expire(key, 70)
    except Exception:
        log.warning("rate limit check failed for %s", bucket, exc_info=True)
        return
    if n > limit_per_min:
        raise ApiError(429, "rate_limited", f"limit is {limit_per_min} per minute, try again soon")
