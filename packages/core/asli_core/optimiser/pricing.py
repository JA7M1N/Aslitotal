"""Price a cart on one platform from the latest matched observations."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from asli_core.optimiser.types import (
    CartLine,
    PlatformCartPrice,
    PricedLine,
    PriceLookup,
    PriceQuote,
    SubstitutesLookup,
)

MAX_AGE_MINUTES = 180


def freshness(observed_at: datetime, now: datetime, max_age_minutes: int) -> float | None:
    """1.0 when fresh, decaying linearly to 0.5 at max age; None if older than max age."""
    age = (now - observed_at).total_seconds() / 60
    if age > max_age_minutes:
        return None
    return 1.0 - 0.5 * max(0.0, age) / max_age_minutes


def _usable(q: PriceQuote | None, now: datetime, max_age: int) -> float | None:
    if q is None or not q.in_stock:
        return None
    decay = freshness(q.observed_at, now, max_age)
    return None if decay is None else q.confidence * decay


def price_cart_on_platform(
    cart_lines: Sequence[CartLine],
    platform_id: str,
    price_lookup: PriceLookup,
    substitutes_lookup: SubstitutesLookup | None,
    now: datetime,
    max_age_minutes: int = MAX_AGE_MINUTES,
) -> PlatformCartPrice:
    lines: list[PricedLine] = []
    missing: list[str] = []
    substituted: list[str] = []
    for cl in cart_lines:
        q = price_lookup(cl.product_id, platform_id)
        conf = _usable(q, now, max_age_minutes)
        if q is not None and conf is not None:
            lines.append(
                PricedLine(
                    cl.product_id,
                    cl.qty,
                    q.price_paise,
                    q.price_paise * cl.qty,
                    conf,
                    q.observed_at,
                )
            )
            continue
        sub_line: PricedLine | None = None
        for sub in substitutes_lookup(cl.product_id, platform_id) if substitutes_lookup else []:
            sconf = _usable(sub.quote, now, max_age_minutes)
            if sconf is None:
                continue
            sub_line = PricedLine(
                cl.product_id,
                cl.qty,
                sub.quote.price_paise,
                sub.quote.price_paise * cl.qty,
                sconf,
                sub.quote.observed_at,
                substitute_product_id=sub.product_id,
                substitute_title=sub.title,
            )
            break
        if sub_line is not None:
            lines.append(sub_line)
            substituted.append(cl.product_id)
        else:
            missing.append(cl.product_id)

    subtotal = sum(line.line_total_paise for line in lines)
    weight = sum(line.line_total_paise for line in lines)
    confidence = (
        sum(line.confidence * line.line_total_paise for line in lines) / weight if weight else 0.0
    )
    return PlatformCartPrice(
        platform_id=platform_id,
        lines=lines,
        subtotal_paise=subtotal,
        missing=missing,
        substituted=substituted,
        confidence=round(confidence, 4),
        last_observed_at=max((line.observed_at for line in lines), default=None),
    )
