"""Per-checkout savings and monthly roll-ups. Method: docs/savings-method.md."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class SavingsEntry:
    fees_paid_paise: int
    avoidable_fees_paise: int
    savings_paise: int
    fee_types: dict[str, int]  # fee_type -> paise paid


def month_key(at: datetime) -> str:
    """Calendar month in IST, e.g. "2026-12"."""
    return at.astimezone(IST).strftime("%Y-%m")


def savings_entry(
    fees: Iterable[tuple[str, int, bool]],
    avoidable_paise: int,
    actual_total_paise: int,
    baseline_expected_paise: int | None,
) -> SavingsEntry:
    """fees: (fee_type, amount_paise, waived). Savings = baseline - actual, floored at 0.

    The baseline is what the same cart would have cost on the user's usual platform, so
    savings are only claimed when we have that price; otherwise 0.
    """
    paid: Counter[str] = Counter()
    for fee_type, amount, waived in fees:
        if not waived and amount > 0:
            paid[fee_type] += amount
    savings = 0
    if baseline_expected_paise is not None:
        savings = max(0, baseline_expected_paise - actual_total_paise)
    total_fees = sum(paid.values())
    return SavingsEntry(
        fees_paid_paise=total_fees,
        avoidable_fees_paise=min(max(0, avoidable_paise), total_fees),
        savings_paise=savings,
        fee_types=dict(paid),
    )


def most_used_platform(platforms: Sequence[str]) -> str | None:
    """Most frequent platform; ties go to the most recent (platforms are oldest first)."""
    if not platforms:
        return None
    counts = Counter(platforms)
    top = max(counts.values())
    for p in reversed(platforms):
        if counts[p] == top:
            return p
    return None  # pragma: no cover


@dataclass
class MonthTotals:
    month: str
    fees_paid_paise: int = 0
    avoidable_fees_paise: int = 0
    savings_paise: int = 0
    checkouts: int = 0
    fee_types: dict[str, int] = field(default_factory=dict)

    def top_fee_types(self, n: int = 3) -> list[tuple[str, int]]:
        return sorted(self.fee_types.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def roll_up(entries: Iterable[tuple[str, SavingsEntry]]) -> list[MonthTotals]:
    """(month, entry) pairs -> month totals, newest month first. Household = all members."""
    months: dict[str, MonthTotals] = {}
    for month, e in entries:
        t = months.setdefault(month, MonthTotals(month))
        t.fees_paid_paise += e.fees_paid_paise
        t.avoidable_fees_paise += e.avoidable_fees_paise
        t.savings_paise += e.savings_paise
        t.checkouts += 1
        for k, v in e.fee_types.items():
            t.fee_types[k] = t.fee_types.get(k, 0) + v
    return sorted(months.values(), key=lambda t: t.month, reverse=True)
