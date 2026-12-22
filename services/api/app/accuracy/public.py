"""City-level accuracy for the public website: aggregates only, never small cells."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accuracy.stats import WINDOW_DAYS
from app.db.models import AccuracyStat, Pincode, Quote
from asli_core.accuracy import MIN_PUBLIC_N, CellStats, merge_cells


async def city_accuracy(session: AsyncSession, city: str) -> dict[str, Any]:
    clusters = (
        select(Pincode.cluster_id)
        .where(func.lower(Pincode.city) == city.strip().lower(), Pincode.cluster_id.is_not(None))
        .distinct()
    )
    rows = (
        await session.scalars(
            select(AccuracyStat).where(
                AccuracyStat.pincode_cluster.in_(clusters),
                AccuracyStat.window_days == WINDOW_DAYS,
            )
        )
    ).all()
    by_cell: dict[tuple[str, str], list[CellStats]] = defaultdict(list)
    by_platform: dict[str, list[CellStats]] = defaultdict(list)
    for r in rows:
        c = CellStats(r.n, r.pct_within_1000, r.mae_paise, r.bias_paise)
        by_cell[(r.platform_id.value, r.time_band)].append(c)
        by_platform[r.platform_id.value].append(c)

    def out(stats: CellStats) -> dict[str, Any]:
        return {
            "n": stats.n,
            "pct_within_10": round(stats.pct_within_1000 * 100, 1),
            "mae_paise": stats.mae_paise,
            "bias_paise": stats.bias_paise,
            "verified": stats.verified,
        }

    platforms = []
    for platform in sorted(by_platform):
        total = merge_cells(by_platform[platform])
        if total.n < MIN_PUBLIC_N:
            continue
        bands = {}
        for band in ("day", "peak", "late"):
            cell = merge_cells(by_cell.get((platform, band), []))
            if cell.n >= MIN_PUBLIC_N:
                bands[band] = out(cell)
        platforms.append({"platform_id": platform, **out(total), "time_bands": bands})
    return {"city": city.strip(), "window_days": WINDOW_DAYS, "platforms": platforms}


async def people_near(session: AsyncSession, cluster_id: str | None, days: int = 30) -> int:
    """Distinct users who looked at quotes in this cluster recently."""
    if not cluster_id:
        return 0
    q = (
        select(func.count(func.distinct(Quote.user_id)))
        .join(Pincode, Pincode.pincode == Quote.pincode)
        .where(
            Pincode.cluster_id == cluster_id,
            Quote.user_id.is_not(None),
            Quote.created_at >= func.now() - func.make_interval(0, 0, 0, days),
        )
    )
    return int(await session.scalar(q) or 0)
