"""match(listing) -> MatchResult. Prefers "no match" over a wrong match."""

from __future__ import annotations

from collections.abc import Sequence

from asli_core.matching.exact import exact_match
from asli_core.matching.features import Features, listing_features, product_features
from asli_core.matching.fuzzy import score
from asli_core.matching.types import ListingIn, MatchResult, ProductRef

AUTO_THRESHOLD = 0.92
REVIEW_THRESHOLD = 0.75
# Conflicts that can never be auto-matched, even on an exact key/EAN hit.
BLOCKING = {"pack_count_conflict", "fat_conflict", "flavour_conflict", "quantity_not_equal"}


def _features(p: ProductRef) -> Features:
    return product_features(p.brand, p.name, p.variant, p.net_qty, p.unit, p.pack_count)


def match(listing: ListingIn, candidates: Sequence[ProductRef]) -> MatchResult:
    lf = listing_features(listing.title, listing.pack_desc)

    hit = exact_match(listing, lf, candidates)
    if hit is not None:
        product, how = hit
        s = score(lf, _features(product))
        blocking = BLOCKING & set(s.conflicts)
        # An EAN hit is trusted even if the title is noisy; a norm_key hit must pass hard rules.
        if how == "ean" or (s.eligible and not blocking):
            return MatchResult(product.id, "auto", 1.0, [f"exact {how}", *s.reasons])

    best: tuple[float, ProductRef, list[str], set[str]] | None = None
    for p in candidates:
        s = score(lf, _features(p))
        if not s.eligible:
            continue
        if best is None or s.value > best[0]:
            best = (s.value, p, s.reasons, set(s.conflicts))
    if best is None:
        return MatchResult(None, "none", 0.0, ["no eligible candidate"])

    value, product, reasons, conflicts = best
    if value >= AUTO_THRESHOLD and not (conflicts & BLOCKING):
        return MatchResult(product.id, "auto", value, reasons)
    if value >= REVIEW_THRESHOLD:
        if conflicts & BLOCKING:
            reasons = [*reasons, "hard rule blocks auto-match"]
        return MatchResult(product.id, "review", value, reasons)
    return MatchResult(None, "none", value, reasons)
