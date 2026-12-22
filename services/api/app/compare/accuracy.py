"""Accuracy badge for a quote option, from accuracy_stats (filled by Prompt 14)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AccuracyStat

BADGE_WINDOW_DAYS = 30
MIN_SAMPLES_VERIFIED = 30
MIN_PCT_VERIFIED = 0.8  # share of checkouts within ₹10 of the quote


def time_band(t: time) -> str:
    """day | peak | late (IST): late 23:00-06:00, peak 07:00-10:00 and 18:00-22:00."""
    h = t.hour
    if h >= 23 or h < 6:
        return "late"
    if 7 <= h < 10 or 18 <= h < 22:
        return "peak"
    return "day"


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
            verified=r.n >= MIN_SAMPLES_VERIFIED and pct >= MIN_PCT_VERIFIED,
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
