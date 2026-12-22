"""Accuracy badge for a quote option, from accuracy_stats (compute_accuracy_stats)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AccuracyStat
from asli_core.accuracy import is_verified, time_band

BADGE_WINDOW_DAYS = 30


@dataclass(frozen=True)
class Badge:
    verified: bool
    pct_within_10: float | None  # percent, 0..100
    n: int

    def as_dict(self) -> dict[str, object]:
        return {"verified": self.verified, "pct_within_10": self.pct_within_10, "n": self.n}


UNVERIFIED = Badge(False, None, 0)


async def platform_badges(
    session: AsyncSession, platforms: list[str], cluster_id: str | None, local_time: time
) -> dict[str, Badge]:
    if not cluster_id or not platforms:
        return {}
    rows = (
        await session.execute(
            select(AccuracyStat).where(
                AccuracyStat.platform_id.in_(platforms),
                AccuracyStat.pincode_cluster == cluster_id,
                AccuracyStat.time_band == time_band(local_time),
                AccuracyStat.window_days == BADGE_WINDOW_DAYS,
            )
        )
    ).scalars()
    out = {}
    for r in rows:
        pct = r.pct_within_1000
        out[r.platform_id.value] = Badge(
            verified=is_verified(r.n, pct),
            pct_within_10=round(pct * 100, 1),
            n=r.n,
        )
    return out


def option_badge(badges: dict[str, Badge], platforms: list[str]) -> Badge:
    """A split is only as verified as its weakest side."""
    sides = [badges.get(p, UNVERIFIED) for p in platforms]
    if not sides or any(b.n == 0 for b in sides):
        return UNVERIFIED
    pcts = [b.pct_within_10 for b in sides if b.pct_within_10 is not None]
    return Badge(
        verified=all(b.verified for b in sides),
        pct_within_10=min(pcts) if pcts else None,
        n=min(b.n for b in sides),
    )
