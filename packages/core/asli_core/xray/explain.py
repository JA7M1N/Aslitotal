"""Fee X-ray: explain each fee on a parsed checkout and say which ones were avoidable."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from asli_core.fees.config import FeeConfig
from asli_core.parsing.models import ParsedCheckout

CONTENT_FILE = Path(__file__).with_name("xray_explanations.yaml")


@lru_cache
def content() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = yaml.safe_load(CONTENT_FILE.read_text(encoding="utf-8"))
    return data


def rupees(paise: int) -> str:
    return f"₹{paise / 100:,.2f}".replace(".00", "")


def clock(hhmm: str) -> str:
    """ "23:00" -> "11 PM", "22:30" -> "10:30 PM"."""
    h, m = (int(x) for x in hhmm.split(":"))
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12} {suffix}" if m == 0 else f"{h12}:{m:02d} {suffix}"


@dataclass(frozen=True)
class FeeExplanation:
    fee_type: str
    label: str
    amount_paise: int
    what_it_is: str
    avoidable: bool
    how_to_avoid: str


@dataclass(frozen=True)
class Xray:
    fees_paid_paise: int
    item_total_paise: int | None
    fee_pct_of_cart: float | None
    explanations: list[FeeExplanation]
    avoidable_total_paise: int


def _threshold(rules: FeeConfig | None, category: str) -> int | None:
    if rules is None:
        return None
    for f in rules.fees:
        if f.category == category and f.applies_below_paise:
            return f.applies_below_paise
    return None


def _window_start(rules: FeeConfig | None) -> str | None:
    if rules is None:
        return None
    for f in rules.fees:
        if f.category == "late_night" and f.window is not None:
            return f.window.start
    return None


def explain_fee(
    fee_type: str, label: str, amount_paise: int, item_total: int | None, rules: FeeConfig | None
) -> FeeExplanation:
    c = content().get(fee_type) or content()["other"]
    avoidable = bool(c.get("avoidable", False))
    how = str(c["how_to_avoid"])
    if fee_type == "delivery":
        threshold = _threshold(rules, "delivery")
        if threshold is not None and item_total is not None:
            gap = threshold - item_total
            if 0 < gap <= int(c.get("avoidable_gap_max_paise", 5000)):
                avoidable, how = True, c["how_to_avoid_gap"].format(gap=rupees(gap))
            else:
                how = c["how_to_avoid_threshold"].format(threshold=rupees(threshold))
    elif fee_type == "small_cart":
        threshold = _threshold(rules, "small_cart")
        if threshold is not None and item_total is not None and threshold > item_total:
            how = c["how_to_avoid_gap"].format(
                threshold=rupees(threshold), gap=rupees(threshold - item_total)
            )
    elif fee_type == "late_night":
        start = _window_start(rules)
        if start:
            how = c["how_to_avoid_window"].format(start=clock(start))
    return FeeExplanation(
        fee_type=fee_type,
        label=label,
        amount_paise=amount_paise,
        what_it_is=str(c["what_it_is"]),
        avoidable=avoidable,
        how_to_avoid=how,
    )


def xray(parsed: ParsedCheckout, rules: FeeConfig | None = None) -> Xray:
    item_total = parsed.item_total_paise
    if item_total is None and parsed.items:
        item_total = sum(i.line_total_paise for i in parsed.items)
    explanations = [
        explain_fee(f.fee_type, f.label_raw, f.charged_paise, item_total, rules)
        for f in parsed.fees
        if f.charged_paise > 0
    ]
    paid = sum(e.amount_paise for e in explanations)
    return Xray(
        fees_paid_paise=paid,
        item_total_paise=item_total,
        fee_pct_of_cart=round(100 * paid / item_total, 1) if item_total else None,
        explanations=explanations,
        avoidable_total_paise=sum(e.amount_paise for e in explanations if e.avoidable),
    )
