"""Best single app: pricing + fees per platform, ranked by expected total."""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence

from asli_core.fees import compute_fees
from asli_core.optimiser.pricing import price_cart_on_platform
from asli_core.optimiser.types import (
    CartLine,
    CompareContext,
    Option,
    PlatformCartPrice,
    PriceLookup,
    RuleSets,
    SubstitutesLookup,
)

# Multiplier on the cheapest known price elsewhere, added for each missing item.
MISSING_ITEM_PENALTY = float(os.environ.get("MISSING_ITEM_PENALTY", "1.0"))
ASSUMED_FEE_CONFIDENCE = 0.9


def cheapest_elsewhere(pricings: Iterable[PlatformCartPrice]) -> dict[str, int]:
    """product_id -> cheapest unit price seen on any platform (exact items first)."""
    exact: dict[str, int] = {}
    any_price: dict[str, int] = {}
    for pc in pricings:
        for line in pc.lines:
            d = any_price if line.substitute_product_id else exact
            if line.product_id not in d or line.unit_price_paise < d[line.product_id]:
                d[line.product_id] = line.unit_price_paise
    return {**any_price, **exact}


def missing_penalty(missing: Sequence[str], qty: dict[str, int], cheapest: dict[str, int]) -> int:
    return round(sum(cheapest.get(p, 0) * qty.get(p, 1) for p in missing) * MISSING_ITEM_PENALTY)


def single_option(
    pricing: PlatformCartPrice,
    rule_sets: RuleSets,
    ctx: CompareContext,
    cart: Sequence[CartLine],
    cheapest: dict[str, int],
) -> Option:
    platform = pricing.platform_id
    qty = {c.product_id: c.qty for c in cart}
    penalty = missing_penalty(pricing.missing, qty, cheapest)
    opt = Option(
        kind="single",
        platforms=[platform],
        subtotal_paise=pricing.subtotal_paise,
        fees={},
        penalty_paise=penalty,
        total_min=0,
        total_expected=0,
        total_max=0,
        confidence=0.0,
        missing=list(pricing.missing),
        substituted=list(pricing.substituted),
        assignment={platform: [line.product_id for line in pricing.lines]},
        pricing={platform: pricing},
        last_observed_at=pricing.last_observed_at,
    )
    rs = rule_sets.get(platform)
    if rs is None:
        opt.excluded_reason = "no_fee_rules"
        return opt
    if not pricing.lines:
        opt.excluded_reason = "not_available"
        return opt
    fees = compute_fees(rs, pricing.subtotal_paise, ctx.fee_context(platform))
    opt.fees = {platform: fees}
    opt.rule_versions = [f"{platform}@{fees.rule_set_version}"]
    base = pricing.subtotal_paise + penalty
    opt.total_min = base + fees.total_min
    opt.total_expected = base + fees.total_expected
    opt.total_max = base + fees.total_max
    coverage = len(pricing.lines) / len(cart) if cart else 0.0
    conf = pricing.confidence * coverage
    if any(line.assumed and line.max > 0 for line in fees.lines):
        conf *= ASSUMED_FEE_CONFIDENCE
    opt.confidence = round(conf, 4)
    if not fees.meets_min_order:
        opt.excluded_reason = "below_min_order"
    return opt


def rank_key(o: Option) -> tuple[int, int, float, int, str]:
    """Eligible first, then expected total, higher confidence, fewer missing, platform id."""
    return (
        1 if o.excluded_reason else 0,
        o.total_expected,
        -o.confidence,
        len(o.missing),
        "+".join(o.platforms),
    )


def best_single(
    cart: Sequence[CartLine],
    platforms: Sequence[str],
    rule_sets: RuleSets,
    ctx: CompareContext,
    price_lookup: PriceLookup,
    substitutes_lookup: SubstitutesLookup | None = None,
    max_age_minutes: int = 180,
) -> list[Option]:
    """All single-app options, ranked; excluded ones (with a reason) at the end."""
    pricings = [
        price_cart_on_platform(cart, p, price_lookup, substitutes_lookup, ctx.at, max_age_minutes)
        for p in sorted(set(platforms))
    ]
    cheapest = cheapest_elsewhere(pricings)
    options = [single_option(pc, rule_sets, ctx, cart, cheapest) for pc in pricings]
    return sorted(options, key=rank_key)
