"""Catalogue search and product details."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlatformListing, PriceObservation, Product
from app.db.repo import latest_prices
from asli_core.domain import MatchStatus
from asli_core.domain.normalise import norm_query, unit_price_paise

USABLE_MATCH = (MatchStatus.AUTO, MatchStatus.CONFIRMED)


def _like_escape(token: str) -> str:
    return token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def search_products(session: AsyncSession, q: str, limit: int) -> list[Product]:
    """Trigram-backed search. Every query token must appear; golden items rank first.

    Falls back to fuzzy word-similarity when the strict token match finds nothing
    (handles typos like "maggie").
    """
    query = norm_query(q)
    tokens = [t for t in query.split() if t]
    if not tokens:
        return []
    score = func.word_similarity(query, Product.search_text)
    strict = (
        select(Product)
        .where(and_(*[Product.search_text.ilike(f"%{_like_escape(t)}%") for t in tokens]))
        .order_by(Product.is_golden.desc(), score.desc(), Product.name, Product.id)
        .limit(limit)
    )
    rows = list((await session.execute(strict)).scalars())
    if rows:
        return rows
    fuzzy = (
        select(Product)
        .where(Product.search_text.op("%>")(query))  # word_similarity(query, text) >= threshold
        .order_by(Product.is_golden.desc(), score.desc(), Product.name, Product.id)
        .limit(limit)
    )
    return list((await session.execute(fuzzy)).scalars())


@dataclass
class PlatformPrice:
    platform_id: str
    listing_id: str
    price_paise: int
    mrp_paise: int | None
    in_stock: bool
    observed_at: datetime
    source: str
    confidence: float
    unit_price_paise: int


async def latest_platform_prices(
    session: AsyncSession, products: list[Product], pincode: str
) -> dict[str, list[PlatformPrice]]:
    """product_id -> newest price per platform at `pincode` (matched listings only)."""
    if not products:
        return {}
    by_id = {p.id: p for p in products}
    listings = list(
        (
            await session.execute(
                select(PlatformListing).where(
                    PlatformListing.product_id.in_(list(by_id)),
                    PlatformListing.match_status.in_(USABLE_MATCH),
                )
            )
        ).scalars()
    )
    obs: dict[str, PriceObservation] = await latest_prices(
        session, [li.id for li in listings], pincode
    )
    best: dict[tuple[str, str], PlatformPrice] = {}
    for li in listings:
        o = obs.get(li.id)
        if o is None or li.product_id is None:
            continue
        p = by_id[li.product_id]
        entry = PlatformPrice(
            platform_id=li.platform_id.value,
            listing_id=li.id,
            price_paise=o.price_paise,
            mrp_paise=o.mrp_paise,
            in_stock=o.in_stock,
            observed_at=o.observed_at,
            source=o.source.value,
            confidence=o.confidence,
            unit_price_paise=unit_price_paise(o.price_paise, p.net_qty, p.unit, p.pack_count),
        )
        k = (p.id, entry.platform_id)
        if k not in best or best[k].observed_at < entry.observed_at:
            best[k] = entry
    out: dict[str, list[PlatformPrice]] = {}
    for (pid, _), entry in sorted(best.items()):
        out.setdefault(pid, []).append(entry)
    return out


def price_summary(prices: list[PlatformPrice]) -> dict[str, Any] | None:
    in_stock = [p for p in prices if p.in_stock]
    if not in_stock:
        return None
    return {
        "price_min_paise": min(p.price_paise for p in in_stock),
        "price_max_paise": max(p.price_paise for p in in_stock),
        "unit_price_min_paise": min(p.unit_price_paise for p in in_stock),
        "unit_price_max_paise": max(p.unit_price_paise for p in in_stock),
        "platform_count": len(in_stock),
    }
