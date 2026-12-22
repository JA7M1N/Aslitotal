"""Sponsored placements: chosen after ranking, returned beside results, never inside them.

Nothing in this module is imported by the optimiser or the compare cache; the compare and
search handlers call it only to fill their separate `sponsored` arrays.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Product, SponsoredPlacement

SLOTS = ("search_top", "substitute_suggestion")
MAX_PER_SLOT = 1


async def live_placements(
    session: AsyncSession, slot: str, now: datetime | None = None
) -> list[tuple[SponsoredPlacement, Product]]:
    now = now or datetime.now(UTC)
    rows = (
        await session.execute(
            select(SponsoredPlacement, Product)
            .join(Product, Product.id == SponsoredPlacement.product_id)
            .where(
                SponsoredPlacement.slot == slot,
                SponsoredPlacement.active.is_(True),
                SponsoredPlacement.starts_at <= now,
                SponsoredPlacement.ends_at > now,
            )
            .order_by(SponsoredPlacement.starts_at, SponsoredPlacement.id)
        )
    ).all()
    return [(sp, p) for sp, p in rows]


def _card(sp: SponsoredPlacement, p: Product) -> dict[str, Any]:
    return {
        "placement_id": str(sp.id),
        "slot": sp.slot,
        "label": sp.label_text or "Sponsored",
        "brand": sp.brand,
        "product": {
            "id": str(p.id),
            "brand": p.brand,
            "name": p.name,
            "variant": p.variant,
            "net_qty": float(p.net_qty),
            "unit": p.unit.value,
            "pack_count": p.pack_count,
            "category": p.category,
        },
    }


async def for_search(
    session: AsyncSession, results: list[Product], now: datetime | None = None
) -> list[dict[str, Any]]:
    """At most one `search_top` card, only when relevant to what the search returned."""
    if not results:
        return []
    categories = {p.category for p in results[:5]}
    for sp, p in await live_placements(session, "search_top", now):
        if p.category in categories:
            return [_card(sp, p)]
    return []


async def for_cart(
    session: AsyncSession, cart: Iterable[Product], now: datetime | None = None
) -> list[dict[str, Any]]:
    """At most one `substitute_suggestion` card: same category as a cart item, not in the cart."""
    items = list(cart)
    ids = {str(p.id) for p in items}
    categories = {p.category for p in items}
    for sp, p in await live_placements(session, "substitute_suggestion", now):
        if str(p.id) not in ids and p.category in categories:
            return [_card(sp, p)]
    return []
