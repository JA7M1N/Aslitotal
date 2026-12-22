"""Cart optimiser: cheapest single app and best 2-app split, with fees and explanations."""

from asli_core.optimiser.compare import CompareResult, compare
from asli_core.optimiser.pricing import freshness, price_cart_on_platform
from asli_core.optimiser.single import best_single
from asli_core.optimiser.split import best_split
from asli_core.optimiser.types import (
    CartLine,
    CompareContext,
    Option,
    PlatformCartPrice,
    PricedLine,
    PriceQuote,
    SubstituteQuote,
)

__all__ = [
    "CartLine",
    "CompareContext",
    "CompareResult",
    "Option",
    "PlatformCartPrice",
    "PriceQuote",
    "PricedLine",
    "SubstituteQuote",
    "best_single",
    "best_split",
    "compare",
    "freshness",
    "price_cart_on_platform",
]
