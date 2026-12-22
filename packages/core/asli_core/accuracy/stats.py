"""Accuracy statistics per platform x pincode cluster x IST time band."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import time
from typing import Literal

TimeBand = Literal["day", "peak", "late"]

WITHIN_PAISE = 1000  # "accurate" = checkout total within ₹10 of our expected total
VERIFIED_MIN_N = 20
VERIFIED_MIN_PCT = 0.85
MIN_PUBLIC_N = 5  # public/aggregate cells with fewer samples are never shown
BIAS_ALERT_PAISE = 1500
BIAS_ALERT_MIN_N = 20


def time_band(t: time) -> TimeBand:
    """IST bands: day 06:00-19:00, peak 19:00-22:00, late 22:00-06:00 (crosses midnight)."""
    if 6 <= t.hour < 19:
        return "day"
    if 19 <= t.hour < 22:
        return "peak"
    return "late"


@dataclass(frozen=True)
class CellStats:
    n: int
    pct_within_1000: float  # 0..1
    mae_paise: int
    bias_paise: int  # mean signed error: positive = checkout cost more than we said

    @property
    def verified(self) -> bool:
        return is_verified(self.n, self.pct_within_1000)


def summarise(errors: Sequence[int]) -> CellStats:
    """errors are actual - expected, in paise."""
    n = len(errors)
    if n == 0:
        return CellStats(0, 0.0, 0, 0)
    within = sum(1 for e in errors if abs(e) <= WITHIN_PAISE)
    return CellStats(
        n=n,
        pct_within_1000=round(within / n, 4),
        mae_paise=round(sum(abs(e) for e in errors) / n),
        bias_paise=round(sum(errors) / n),
    )


def merge_cells(cells: Iterable[CellStats]) -> CellStats:
    """n-weighted combination of cells (used for city-level public aggregates)."""
    cells = [c for c in cells if c.n > 0]
    n = sum(c.n for c in cells)
    if n == 0:
        return CellStats(0, 0.0, 0, 0)
    return CellStats(
        n=n,
        pct_within_1000=round(sum(c.pct_within_1000 * c.n for c in cells) / n, 4),
        mae_paise=round(sum(c.mae_paise * c.n for c in cells) / n),
        bias_paise=round(sum(c.bias_paise * c.n for c in cells) / n),
    )


def is_verified(n: int, pct_within_1000: float) -> bool:
    return n >= VERIFIED_MIN_N and pct_within_1000 >= VERIFIED_MIN_PCT


def bias_alert(stats: CellStats) -> bool:
    """Systematic over/under-estimate worth an admin's attention."""
    return stats.n >= BIAS_ALERT_MIN_N and abs(stats.bias_paise) > BIAS_ALERT_PAISE
