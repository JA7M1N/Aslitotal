"""Comparable substitutes: same category, ranked by unit price, never presented as identical."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from asli_core.domain.normalise import unit_price_paise
from asli_core.matching.types import ProductRef


@dataclass(frozen=True)
class Substitute:
    product: ProductRef
    price_paise: int
    unit_price_paise: int
    is_identical: bool = False


def rank_substitutes(
    product: ProductRef,
    priced: Sequence[tuple[ProductRef, int]],
    limit: int = 10,
) -> list[Substitute]:
    """`priced` = (candidate, current price in paise) at one platform and pincode."""
    out = [
        Substitute(
            product=p,
            price_paise=price,
            unit_price_paise=unit_price_paise(price, p.net_qty, p.unit, p.pack_count),
        )
        for p, price in priced
        if p.id != product.id
        and p.category is not None
        and p.category == product.category
        and p.unit == product.unit
    ]
    out.sort(key=lambda s: (s.unit_price_paise, s.price_paise, s.product.id))
    return out[:limit]
