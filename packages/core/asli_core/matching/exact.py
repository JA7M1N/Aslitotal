"""Exact matching: EAN first, then canonical norm_key."""

from __future__ import annotations

from collections.abc import Sequence

from asli_core.domain.normalise import norm_key
from asli_core.matching.features import Features, canonical_brand
from asli_core.matching.types import ListingIn, ProductRef


def _ean(value: str | None) -> str | None:
    digits = "".join(c for c in (value or "") if c.isdigit())
    return digits.lstrip("0") or None if len(digits) in (8, 12, 13, 14) else None


def listing_norm_key(features: Features) -> str | None:
    """norm_key a listing would have, built like the golden import (brand words removed)."""
    if features.brand is None or features.quantity is None:
        return None
    brand_words = set(canonical_brand(features.brand).lower().replace("'", " ").split())
    seen: list[str] = []
    for w in features.title.split():
        if w not in brand_words and w not in seen:
            seen.append(w)
    q = features.quantity
    return norm_key(features.brand, " ".join(seen), q.net_qty, q.unit, q.pack_count)


def exact_match(
    listing: ListingIn, features: Features, candidates: Sequence[ProductRef]
) -> tuple[ProductRef, str] | None:
    ean = _ean(listing.ean)
    if ean:
        for p in candidates:
            if _ean(p.ean) == ean:
                return p, "ean"
    key = listing_norm_key(features)
    if key:
        for p in candidates:
            if p.norm_key and p.norm_key == key:
                return p, "norm_key"
    return None
