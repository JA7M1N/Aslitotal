"""DB side of matching: candidate retrieval, applying results, embeddings, substitutes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, PlatformListing, Product
from app.db.repo.prices import latest_prices
from asli_core.domain import MatchStatus, PlatformId
from asli_core.domain.normalise import compact_quantity
from asli_core.matching import ListingIn, MatchResult, ProductRef, listing_features, match
from asli_core.matching.embed import Encoder, get_encoder, product_text
from asli_core.matching.exact import listing_norm_key
from asli_core.matching.substitutes import Substitute, rank_substitutes

EMBED_TOP_K = 20
# Manual decisions are never overwritten by the automatic matcher.
MANUAL = (MatchStatus.CONFIRMED, MatchStatus.REJECTED)
USABLE = (MatchStatus.AUTO, MatchStatus.CONFIRMED)


def to_ref(p: Product) -> ProductRef:
    return ProductRef(
        id=str(p.id),
        brand=p.brand,
        name=p.name,
        variant=p.variant,
        net_qty=p.net_qty,
        unit=p.unit,
        pack_count=p.pack_count,
        ean=p.ean,
        norm_key=p.norm_key,
        category=p.category,
    )


async def candidates_for(
    session: AsyncSession, listing: ListingIn, encoder: Encoder | None = None
) -> list[ProductRef]:
    lf = listing_features(listing.title, listing.pack_desc)
    conds: list[Any] = []
    if listing.ean:
        conds.append(Product.ean == listing.ean)
    key = listing_norm_key(lf)
    if key:
        conds.append(Product.norm_key == key)
    if lf.brand:
        conds.append(Product.brand.ilike(lf.brand))
    found: dict[str, Product] = {}
    if conds:
        for p in (await session.scalars(select(Product).where(or_(*conds)).limit(500))).all():
            found[str(p.id)] = p
    enc = encoder or get_encoder()
    vec = enc.encode([listing.title])[0]
    stmt = (
        select(Product)
        .where(Product.embedding.is_not(None))
        .order_by(Product.embedding.cosine_distance(vec))
        .limit(EMBED_TOP_K)
    )
    for p in (await session.scalars(stmt)).all():
        found.setdefault(str(p.id), p)
    return [to_ref(p) for p in found.values()]


@dataclass
class ListingMatch:
    listing_id: str
    result: MatchResult | None
    skipped: str | None = None


async def match_listing(
    session: AsyncSession, listing_id: str, encoder: Encoder | None = None
) -> ListingMatch:
    li = await session.get(PlatformListing, listing_id, with_for_update=True)
    if li is None:
        return ListingMatch(listing_id, None, "missing")
    if li.match_status in MANUAL:
        return ListingMatch(listing_id, None, "manual_decision")
    listing = ListingIn(li.platform_title, li.platform_id.value, li.pack_desc)
    result = match(listing, await candidates_for(session, listing, encoder))
    li.product_id = result.product_id
    li.match_status = MatchStatus(result.status)
    li.match_score = result.score
    await session.flush()
    return ListingMatch(listing_id, result)


async def rebuild_embeddings(
    session: AsyncSession, encoder: Encoder | None = None, *, force: bool = False, batch: int = 256
) -> int:
    enc = encoder or get_encoder()
    stmt = select(Product)
    if not force:
        stmt = stmt.where(Product.embedding.is_(None))
    products = list((await session.scalars(stmt)).all())
    for i in range(0, len(products), batch):
        chunk = products[i : i + batch]
        texts = [
            product_text(
                p.brand, p.name, p.variant, compact_quantity(p.net_qty, p.unit, p.pack_count)
            )
            for p in chunk
        ]
        for p, vec in zip(chunk, enc.encode(texts), strict=True):
            p.embedding = vec
    await session.flush()
    return len(products)


async def decide(
    session: AsyncSession,
    listing_id: str,
    action: str,
    product_id: str | None,
    actor: str,
) -> PlatformListing | None:
    li = await session.get(PlatformListing, listing_id, with_for_update=True)
    if li is None:
        return None
    before = {"product_id": li.product_id and str(li.product_id), "status": li.match_status.value}
    if action == "confirm":
        if li.product_id is None:
            raise ValueError("nothing to confirm: listing has no proposed product")
        li.match_status = MatchStatus.CONFIRMED
    elif action == "reject":
        li.product_id = None
        li.match_status = MatchStatus.REJECTED
    elif action == "reassign":
        if product_id is None or await session.get(Product, product_id) is None:
            raise ValueError("reassign needs an existing product_id")
        li.product_id = product_id
        li.match_status = MatchStatus.CONFIRMED
    else:
        raise ValueError(f"unknown action {action}")
    li.match_score = 1.0 if li.match_status == MatchStatus.CONFIRMED else li.match_score
    after = {"product_id": li.product_id and str(li.product_id), "status": li.match_status.value}
    session.add(
        AuditLog(
            actor=actor,
            action=f"matching.{action}",
            entity="platform_listing",
            entity_id=str(li.id),
            diff={"before": before, "after": after},
        )
    )
    await session.flush()
    return li


async def report_wrong_match(
    session: AsyncSession,
    platform_id: PlatformId,
    listing_id: str | None,
    product_id: str | None,
    reason: str,
    user_id: str,
) -> int:
    """User report: move matching listing(s) back to review. Returns how many moved."""
    conds: list[Any] = [PlatformListing.platform_id == platform_id]
    if listing_id:
        conds.append(PlatformListing.id == listing_id)
    else:
        conds.append(PlatformListing.product_id == product_id)
    conds.append(PlatformListing.match_status.in_(USABLE))
    res = await session.execute(
        update(PlatformListing)
        .where(*conds)
        .values(match_status=MatchStatus.REVIEW)
        .returning(PlatformListing.id)
    )
    ids = [str(r[0]) for r in res.all()]
    for lid in ids:
        session.add(
            AuditLog(
                actor=f"user:{user_id}",
                action="matching.report",
                entity="platform_listing",
                entity_id=lid,
                diff={"reason": reason[:500]},
            )
        )
    await session.flush()
    return len(ids)


async def comparable_substitutes(
    session: AsyncSession, product_id: str, platform: PlatformId, pincode: str, limit: int = 10
) -> list[Substitute]:
    product = await session.get(Product, product_id)
    if product is None or product.category is None:
        return []
    rows = (
        await session.execute(
            select(PlatformListing, Product)
            .join(Product, Product.id == PlatformListing.product_id)
            .where(
                PlatformListing.platform_id == platform,
                PlatformListing.match_status.in_(USABLE),
                Product.category == product.category,
                Product.id != product.id,
            )
        )
    ).all()
    prices = await latest_prices(session, [str(li.id) for li, _ in rows], pincode)
    priced: dict[str, tuple[ProductRef, int]] = {}
    for li, p in rows:
        o = prices.get(str(li.id)) or prices.get(li.id)
        if o is None or not o.in_stock:
            continue
        ref = to_ref(p)
        if ref.id not in priced or o.price_paise < priced[ref.id][1]:
            priced[ref.id] = (ref, o.price_paise)
    return rank_substitutes(to_ref(product), list(priced.values()), limit)
