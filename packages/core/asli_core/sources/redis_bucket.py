"""Redis token bucket shared by all worker processes (one bucket per adapter)."""

from __future__ import annotations

from typing import Any

# KEYS[1] bucket key; ARGV: rate/s, burst. Uses Redis server time so all clients agree.
_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000
local rate = tonumber(ARGV[1])
local burst = tonumber(ARGV[2])
local state = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(state[1])
local ts = tonumber(state[2])
if tokens == nil then tokens = burst; ts = now end
tokens = math.min(burst, tokens + (now - ts) * rate)
local wait = 0
if tokens >= 1 then
  tokens = tokens - 1
else
  wait = (1 - tokens) / rate
end
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', tostring(now))
redis.call('EXPIRE', KEYS[1], math.ceil(burst / rate) + 60)
return tostring(wait)
"""


class RedisTokenBucket:
    def __init__(self, redis: Any) -> None:
        self._redis = redis
        self._script = redis.register_script(_LUA)

    async def acquire(self, key: str, rate_per_s: float, burst: float) -> float:
        raw = await self._script(keys=[key], args=[rate_per_s, burst])
        return float(raw.decode() if isinstance(raw, bytes) else raw)
