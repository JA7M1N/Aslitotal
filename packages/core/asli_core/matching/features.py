"""Feature extraction for product matching: brand, variant tokens, quantity, pack type."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from importlib.resources import files
from typing import Any

import yaml

from asli_core.domain.enums import Unit
from asli_core.domain.normalise import ParsedQuantity, norm_title, parse_quantity

# Attribute groups whose values must agree. A conflict inside a group blocks auto-matching.
# Multi-word values are listed before their sub-phrases (longest first wins).
VARIANT_GROUPS: dict[str, tuple[str, ...]] = {
    "fat": (
        "double toned",
        "full cream",
        "toned",
        "skimmed",
        "skim",
        "slim",
        "low fat",
        "standardised",
        "standardized",
        "cow",
        "buffalo",
    ),
    "flavour": (
        "magic masala",
        "masala munch",
        "chocolate chip",
        "mixed fruit",
        "kitchen king",
        "cream onion",
        "salted",
        "unsalted",
        "masala",
        "plain",
        "classic",
        "chocolate",
        "strawberry",
        "vanilla",
        "mango",
        "orange",
        "lemon",
        "tomato",
        "cashew",
        "elaichi",
        "original",
        "spicy",
        "sweet",
        "white",
        "brown",
        "multigrain",
        "sunflower",
        "mustard",
        "groundnut",
        "turmeric",
        "chilli",
        "coriander",
        "diet",
        "zero",
    ),
}
SYNONYMS = {
    "skim": "skimmed",
    "standardized": "standardised",
    "lime": "lemon",
    "choco": "chocolate",
    "haldi": "turmeric",
}
PACK_TYPES = (
    "tetra pak",
    "tetra",
    "pouch",
    "bottle",
    "jar",
    "can",
    "box",
    "sachet",
    "refill",
    "tin",
)

_QTY_TOKEN_RE = re.compile(
    r"(?:pack|set|combo|box)\s+of\s+\d+|\d+\s*[x×*]\s*\d+(?:\.\d+)?\s*[a-zऀ-ॿ]+|"
    r"\d+(?:\.\d+)?\s*(?:g|gm|gms|kg|kgs|ml|l|ltr|litre|litres|pcs|pc|n)\b(?:\s*[x×*]\s*\d+)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Features:
    title: str  # norm_title without quantity tokens
    core: str  # title without brand words (for text similarity)
    brand: str | None
    variants: dict[str, str]  # group -> value
    quantity: ParsedQuantity | None
    pack_type: str | None
    is_private_label: bool

    @property
    def total_qty(self) -> tuple[Decimal, Unit] | None:
        if self.quantity is None:
            return None
        return self.quantity.total_qty, self.quantity.unit

    @property
    def pack_count(self) -> int:
        return self.quantity.pack_count if self.quantity else 1


@lru_cache
def _dictionary() -> dict[str, Any]:
    raw = files("asli_core.matching").joinpath("brands.yaml").read_text(encoding="utf-8")
    data: dict[str, Any] = yaml.safe_load(raw)
    return data


@lru_cache
def brand_aliases() -> tuple[tuple[str, str], ...]:
    """(normalised alias, canonical brand), longest alias first."""
    pairs = [
        (norm_title(alias), canonical)
        for canonical, aliases in _dictionary()["brands"].items()
        for alias in [canonical, *aliases]
    ]
    return tuple(sorted(set(pairs), key=lambda p: len(p[0]), reverse=True))


@lru_cache
def private_labels() -> tuple[tuple[str, str], ...]:
    """(normalised private brand, platform id), longest first."""
    pairs = [
        (norm_title(name), platform)
        for platform, names in (_dictionary().get("private_labels") or {}).items()
        for name in names or []
    ]
    return tuple(sorted(pairs, key=lambda p: len(p[0]), reverse=True))


def _contains(text: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text) is not None


def detect_brand(text: str) -> tuple[str | None, bool]:
    """Return (canonical brand, is_private_label) for a normalised title."""
    for alias, _platform in private_labels():
        if alias and _contains(text, alias):
            return alias, True
    for alias, canonical in brand_aliases():
        if alias and _contains(text, alias):
            return canonical, False
    return None, False


def canonical_brand(brand: str) -> str:
    found, _ = detect_brand(norm_title(brand))
    return found or brand


def detect_variants(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for group, values in VARIANT_GROUPS.items():
        for value in values:
            if _contains(text, value):
                out[group] = SYNONYMS.get(value, value)
                break
    return out


def strip_brand(text: str, brand: str | None) -> str:
    """Remove every alias of `brand` from a normalised title (brand is compared separately)."""
    if brand is None:
        return text
    for alias, canonical in brand_aliases():
        if canonical == brand:
            text = re.sub(rf"(?<!\w){re.escape(alias)}(?!\w)", " ", text)
    for alias, _ in private_labels():
        if alias == brand:
            text = re.sub(rf"(?<!\w){re.escape(alias)}(?!\w)", " ", text)
    return " ".join(text.split())


def _strip_quantity(text: str) -> str:
    return " ".join(_QTY_TOKEN_RE.sub(" ", text).split())


def _quantity(text: str) -> ParsedQuantity | None:
    try:
        return parse_quantity(text)
    except ValueError:
        return None


def listing_features(title: str, pack_desc: str | None = None) -> Features:
    raw = f"{title} {pack_desc or ''}".strip()
    norm = norm_title(raw)
    for k, v in SYNONYMS.items():
        norm = re.sub(rf"(?<!\w){k}(?!\w)", v, norm)
    brand, private = detect_brand(norm)
    title = _strip_quantity(norm)
    return Features(
        title=title,
        core=strip_brand(title, brand),
        brand=brand,
        variants=detect_variants(norm),
        quantity=_quantity(raw),
        pack_type=next((p for p in PACK_TYPES if _contains(norm, p)), None),
        is_private_label=private,
    )


def product_features(
    brand: str,
    name: str,
    variant: str | None,
    net_qty: Decimal,
    unit: Unit | str,
    pack_count: int,
) -> Features:
    norm = norm_title(f"{brand} {name} {variant or ''}")
    for k, v in SYNONYMS.items():
        norm = re.sub(rf"(?<!\w){k}(?!\w)", v, norm)
    _, private = detect_brand(norm)
    title = _strip_quantity(norm)
    canon = canonical_brand(brand)
    return Features(
        title=title,
        core=strip_brand(title, canon),
        brand=canon,
        variants=detect_variants(norm),
        quantity=ParsedQuantity(Decimal(net_qty), Unit(unit), pack_count),
        pack_type=next((p for p in PACK_TYPES if _contains(norm, p)), None),
        is_private_label=private,
    )
