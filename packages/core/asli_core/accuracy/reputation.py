"""Contributor reputation (0..1): how much we trust a user's contributed facts."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum

DEFAULT_REPUTATION = 0.5
OUTLIER_MADS = 3.0
MIN_CONSENSUS = 3  # need this many other observations before judging a price


class ReputationEvent(StrEnum):
    AGREES = "agrees"  # prices close to what others saw
    INCONSISTENT = "inconsistent"  # the bill didn't add up
    OUTLIER = "outlier"  # a price > 3 MAD from the median of others


_DELTA = {
    ReputationEvent.AGREES: 0.02,
    ReputationEvent.INCONSISTENT: -0.05,
    ReputationEvent.OUTLIER: -0.1,
}


def update_reputation(score: float, event: ReputationEvent) -> float:
    return round(min(1.0, max(0.0, score + _DELTA[event])), 4)


def median(values: Sequence[float]) -> float:
    s = sorted(values)
    if not s:
        raise ValueError("median of empty sequence")
    mid = len(s) // 2
    return float(s[mid]) if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def median_abs_deviation(values: Sequence[float]) -> float:
    m = median(values)
    return median([abs(v - m) for v in values])


def is_outlier(value: float, others: Sequence[float]) -> bool | None:
    """True/False against the consensus of ``others``; None when there isn't one yet.

    MAD is floored at 2% of the median (and 1 rupee), so identical prices don't make every
    tiny difference an outlier.
    """
    if len(others) < MIN_CONSENSUS:
        return None
    m = median(others)
    mad = max(median_abs_deviation(others), abs(m) * 0.02, 100.0)
    return abs(value - m) > OUTLIER_MADS * mad
