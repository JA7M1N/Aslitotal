"""Redis cache for pincode lookups (24 h). Cache failures never break a request."""

import json
import logging
from typing import Any

from app.redis_client import get_redis

TTL_SECONDS = 24 * 3600
log = logging.getLogger(__name__)


def pincode_key(pincode: str) -> str:
    return f"loc:pincode:{pincode}"


def resolve_key(lat_r: float, lng_r: float) -> str:
    return f"loc:resolve:{lat_r:.3f}:{lng_r:.3f}"


async def cache_get(key: str) -> Any | None:
    try:
        raw = await get_redis().get(key)
    except Exception:  # noqa: BLE001
        log.warning("location cache read failed")
        return None
    return json.loads(raw) if raw else None


async def cache_set(key: str, value: Any) -> None:
    try:
        await get_redis().set(key, json.dumps(value), ex=TTL_SECONDS)
    except Exception:  # noqa: BLE001
        log.warning("location cache write failed")


async def invalidate_pincode(pincode: str) -> None:
    try:
        await get_redis().delete(pincode_key(pincode))
    except Exception:  # noqa: BLE001
        log.warning("location cache invalidate failed")
