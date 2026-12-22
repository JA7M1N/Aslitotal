"""Product matching: listing -> canonical product (prefer no match over a wrong match)."""

from asli_core.matching.features import Features, listing_features, product_features
from asli_core.matching.matcher import AUTO_THRESHOLD, REVIEW_THRESHOLD, match
from asli_core.matching.substitutes import Substitute, rank_substitutes
from asli_core.matching.types import ListingIn, MatchResult, ProductRef

__all__ = [
    "AUTO_THRESHOLD",
    "REVIEW_THRESHOLD",
    "Features",
    "ListingIn",
    "MatchResult",
    "ProductRef",
    "Substitute",
    "listing_features",
    "match",
    "product_features",
    "rank_substitutes",
]
