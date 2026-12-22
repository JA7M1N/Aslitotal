"""Optimiser inputs and outputs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, time

from asli_core.domain import PlatformId
from asli_core.fees import FeeContext, FeeResult, RuleSet

PLATFORM_NAMES: dict[str, str] = {
    "blinkit": "Blinkit",
    "zepto": "Zepto",
    "instamart": "Instamart",
    "flipkart_minutes": "Flipkart Minutes",
    "bb_now": "BB Now",
    "amazon_now": "Amazon Now",
    "jiomart": "JioMart",
    "dmart_ready": "DMart Ready",
}


def name(platform: str) -> str:
    return PLATFORM_NAMES.get(platform, platform)


def rupees(paise: int) -> str:
    return f"₹{paise / 100:,.2f}".replace(".00", "")


@dataclass(frozen=True)
class CartLine:
    product_id: str
    qty: int
    title: str = ""


@dataclass(frozen=True)
class PriceQuote:
    price_paise: int  # per unit (one pack)
    observed_at: datetime
    confidence: float
    in_stock: bool = True
    listing_id: str | None = None
    title: str | None = None


@dataclass(frozen=True)
class SubstituteQuote:
    product_id: str
    title: str
    quote: PriceQuote


# (product_id, platform_id) -> latest quote or None
PriceLookup = Callable[[str, str], PriceQuote | None]
# (product_id, platform_id) -> substitutes, best first
SubstitutesLookup = Callable[[str, str], list[SubstituteQuote]]


@dataclass(frozen=True)
class CompareContext:
    pincode: str
    city: str
    local_time: time
    at: datetime
    conditions: frozenset[str] = frozenset()
    conditions_unknown: bool = True
    memberships: frozenset[str] = frozenset()
    user_flags: frozenset[str] = frozenset()

    def fee_context(self, platform: str, **changes: object) -> FeeContext:
        kw: dict[str, object] = {
            "platform_id": PlatformId(platform),
            "pincode": self.pincode,
            "city": self.city,
            "local_time": self.local_time,
            "conditions": self.conditions,
            "conditions_unknown": self.conditions_unknown,
            "memberships": self.memberships,
            "user_flags": self.user_flags,
        }
        kw.update(changes)
        return FeeContext(**kw)  # type: ignore[arg-type]


@dataclass(frozen=True)
class PricedLine:
    product_id: str
    qty: int
    unit_price_paise: int
    line_total_paise: int
    confidence: float
    observed_at: datetime
    substitute_product_id: str | None = None
    substitute_title: str | None = None


@dataclass
class PlatformCartPrice:
    platform_id: str
    lines: list[PricedLine]
    subtotal_paise: int
    missing: list[str]
    substituted: list[str]
    confidence: float
    last_observed_at: datetime | None


@dataclass
class Option:
    """One way to buy the cart: a single app or a split across apps."""

    kind: str  # "single" | "split"
    platforms: list[str]
    subtotal_paise: int
    fees: dict[str, FeeResult]  # per platform
    penalty_paise: int  # missing-item penalty, shown as "not available"
    total_min: int
    total_expected: int
    total_max: int
    confidence: float
    missing: list[str]
    substituted: list[str]
    assignment: dict[str, list[str]] = field(default_factory=dict)  # platform -> product ids
    pricing: dict[str, PlatformCartPrice] = field(default_factory=dict)
    excluded_reason: str | None = None
    rank: int | None = None
    nudges: list[str] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)
    rule_versions: list[str] = field(default_factory=list)
    last_observed_at: datetime | None = None


RuleSets = dict[str, RuleSet]  # platform -> active rule set for the pincode
