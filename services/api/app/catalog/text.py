"""Catalogue text helpers shared by imports and matching."""

from decimal import Decimal

from asli_core.domain import Unit
from asli_core.domain.normalise import compact_quantity, norm_title


def key_variant(brand: str, name: str, variant: str | None) -> str:
    """Variant part of norm_key: the product's name + variant without the brand words.

    Using the name keeps different products of one brand and size apart
    (e.g. Tata Salt 1 kg vs Tata Tea 1 kg).
    """
    brand_words = set(norm_title(brand).split())
    words = norm_title(f"{name} {variant or ''}").split()
    seen: list[str] = []
    for w in words:
        if w not in brand_words and w not in seen:
            seen.append(w)
    return " ".join(seen)


def search_text_for(
    brand: str, name: str, variant: str | None, net_qty: Decimal, unit: Unit, pack_count: int
) -> str:
    return " ".join(
        part
        for part in (
            norm_title(brand),
            norm_title(name),
            norm_title(variant or ""),
            compact_quantity(net_qty, unit, pack_count),
        )
        if part
    )
