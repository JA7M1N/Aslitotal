"""Fuzzy scoring of a listing against one candidate product."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from rapidfuzz import fuzz

from asli_core.matching.features import Features

QTY_TOLERANCE = Decimal("0.10")
WEIGHTS = {"text": 0.55, "variant": 0.20, "quantity": 0.15, "pack": 0.10}


@dataclass
class Score:
    value: float
    eligible: bool  # passes candidate filters (brand, quantity within ±10%)
    conflicts: list[str] = field(default_factory=list)  # hard-rule violations blocking auto
    reasons: list[str] = field(default_factory=list)


def quantity_ratio(a: Features, b: Features) -> float | None:
    """Relative difference of total quantity (same unit), or None if incomparable."""
    qa, qb = a.total_qty, b.total_qty
    if qa is None or qb is None or qa[1] != qb[1]:
        return None
    big = max(qa[0], qb[0])
    if big == 0:
        return None
    return float(abs(qa[0] - qb[0]) / big)


def score(listing: Features, product: Features) -> Score:
    reasons: list[str] = []
    conflicts: list[str] = []

    # --- candidate filters -------------------------------------------------------------
    if listing.is_private_label != product.is_private_label:
        return Score(0.0, False, ["private_label_vs_brand"], ["private label vs brand"])
    if listing.brand is None or product.brand is None or listing.brand != product.brand:
        return Score(0.0, False, ["brand_mismatch"], [f"brand {listing.brand}≠{product.brand}"])
    ratio = quantity_ratio(listing, product)
    if ratio is None:
        return Score(0.0, False, ["quantity_unknown"], ["quantity missing or different unit"])
    if Decimal(str(ratio)) > QTY_TOLERANCE:
        return Score(0.0, False, ["quantity_mismatch"], [f"quantity differs by {ratio:.0%}"])

    # --- components ----------------------------------------------------------------------
    text = fuzz.token_set_ratio(listing.title, product.title) / 100.0

    variant = 1.0
    for group in set(listing.variants) | set(product.variants):
        lv, pv = listing.variants.get(group), product.variants.get(group)
        if lv and pv and lv != pv:
            conflicts.append(f"{group}_conflict")
            reasons.append(f"{group}: {lv} vs {pv}")
            variant = 0.0
        elif (lv is None) != (pv is None):
            variant = min(variant, 0.5)
            reasons.append(f"{group} missing on one side")

    quantity = 1.0 - ratio / float(QTY_TOLERANCE)
    if ratio > 0:
        conflicts.append("quantity_not_equal")
        reasons.append(f"quantity differs by {ratio:.1%}")

    pack = 1.0 if listing.pack_count == product.pack_count else 0.0
    if not pack:
        conflicts.append("pack_count_conflict")
        reasons.append(f"pack count {listing.pack_count} vs {product.pack_count}")

    value = (
        WEIGHTS["text"] * text
        + WEIGHTS["variant"] * variant
        + WEIGHTS["quantity"] * quantity
        + WEIGHTS["pack"] * pack
    )
    reasons.insert(0, f"text {text:.2f}")
    return Score(round(value, 4), True, conflicts, reasons)
