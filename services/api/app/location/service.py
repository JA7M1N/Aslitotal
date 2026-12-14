"""Pincode resolution and details."""

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Pincode, PlatformCoverage
from app.location.cache import cache_get, cache_set, pincode_key, resolve_key
from asli_core.domain import PLATFORM_IDS, CoverageStatus
from asli_core.domain.geo import bounding_box, haversine_km, round_coord

log = logging.getLogger(__name__)

SEARCH_RADII_KM = (5.0, 25.0, 100.0)
CANDIDATES = 25


def _pincode_dict(p: Pincode) -> dict[str, Any]:
    return {
        "pincode": p.pincode,
        "city": p.city,
        "state": p.state,
        "cluster_id": p.cluster_id,
    }


async def resolve_nearest(session: AsyncSession, lat: float, lng: float) -> dict[str, Any] | None:
    """Nearest pincode to (lat, lng). Coordinates are rounded to 3 dp before any use."""
    lat_r, lng_r = round_coord(lat), round_coord(lng)
    log.info("resolve pincode lat=%s lng=%s", lat_r, lng_r)
    key = resolve_key(lat_r, lng_r)
    cached = await cache_get(key)
    if cached is not None:
        return dict(cached)

    for radius in SEARCH_RADII_KM:
        min_lat, max_lat, min_lng, max_lng = bounding_box(lat_r, lng_r, radius)
        # Index-friendly bounding-box prefilter on (lat, lng), then exact haversine in Python.
        stmt = (
            select(Pincode)
            .where(Pincode.lat.between(min_lat, max_lat), Pincode.lng.between(min_lng, max_lng))
            .order_by(
                (Pincode.lat - lat_r) * (Pincode.lat - lat_r)
                + (Pincode.lng - lng_r) * (Pincode.lng - lng_r)
            )
            .limit(CANDIDATES)
        )
        rows = list((await session.execute(stmt)).scalars())
        scored = [(haversine_km(lat_r, lng_r, p.lat, p.lng), p) for p in rows]
        scored = [(d, p) for d, p in scored if d <= radius]
        if scored:
            dist, best = min(scored, key=lambda t: (t[0], t[1].pincode))
            result = {**_pincode_dict(best), "distance_km": round(dist, 2)}
            await cache_set(key, result)
            return result
    return None


async def pincode_details(session: AsyncSession, pincode: str) -> dict[str, Any] | None:
    """Pincode facts (cached 24 h) plus live coverage for every platform."""
    details = await cache_get(pincode_key(pincode))
    if details is None:
        p = await session.get(Pincode, pincode)
        if p is None:
            return None
        details = _pincode_dict(p)
        await cache_set(pincode_key(pincode), details)

    rows = (
        await session.execute(select(PlatformCoverage).where(PlatformCoverage.pincode == pincode))
    ).scalars()
    by_platform = {r.platform_id.value: r for r in rows}
    platforms = []
    for pid in PLATFORM_IDS:
        row = by_platform.get(pid)
        platforms.append(
            {
                "platform_id": pid,
                "status": row.status.value if row else CoverageStatus.UNKNOWN.value,
                "observed_at": row.observed_at if row else None,
                "source": row.source if row else None,
            }
        )
    return {**details, "platforms": platforms}
