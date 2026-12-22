"""Error of a quote against the checkout the user actually saw."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

MIN_OVERLAP = 0.7


@dataclass(frozen=True)
class QuotedLine:
    product_id: str
    qty: int
    unit_price_paise: int


def item_overlap(quoted: Mapping[str, int], actual: Mapping[str, int]) -> float:
    """Share of distinct products in common, over the larger of the two baskets."""
    q = {p for p, n in quoted.items() if n > 0}
    a = {p for p, n in actual.items() if n > 0}
    if not q or not a:
        return 0.0
    return len(q & a) / max(len(q), len(a))


def adjusted_expected(
    expected_total: int,
    quoted: Sequence[QuotedLine],
    actual_qty: Mapping[str, int],
    extra_actual_paise: int = 0,
) -> int:
    """Re-base our expected total on what was actually bought.

    Quantity changes and dropped items are priced at our quoted unit price; items bought that
    we never quoted (``extra_actual_paise``, their line totals from the bill) are added as is.
    Fees are left alone: they are what the quote is being checked on.
    """
    total = expected_total
    for line in quoted:
        total += (actual_qty.get(line.product_id, 0) - line.qty) * line.unit_price_paise
    return total + extra_actual_paise


def quote_error(
    actual_total: int,
    expected_total: int,
    quoted: Sequence[QuotedLine],
    actual_qty: Mapping[str, int],
    extra_actual_paise: int = 0,
) -> int:
    """actual - expected (paise), after scaling for basket differences."""
    return actual_total - adjusted_expected(expected_total, quoted, actual_qty, extra_actual_paise)
