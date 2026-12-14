import os
import uuid

from redis.asyncio import Redis

from asli_core.sources.redis_bucket import RedisTokenBucket


async def test_redis_token_bucket_caps_burst_then_refills() -> None:
    r = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    bucket = RedisTokenBucket(r)
    key = f"test:bucket:{uuid.uuid4()}"
    waits = [await bucket.acquire(key, rate_per_s=1.0, burst=3) for _ in range(5)]
    assert waits[:3] == [0.0, 0.0, 0.0]
    assert all(0 < w <= 1.0 for w in waits[3:])
    assert await r.ttl(key) > 0
    await r.delete(key)
    await r.aclose()
