"""refresh_golden_prices: fetch golden-SKU prices for one pincode cluster via the runner."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Pincode, PlatformListing, PriceObservation, Product
from app.db.repo import latest_price
from asli_core.domain import MatchStatus, PlatformId, PriceSource, new_id
from asli_core.sources import AdapterBlocked, AdapterRunner, CircuitOpen, SourceItem
from asli_core.sources.mock import MockAdapter

log = logging.getLogger(__name__)


@dataclass
class RefreshReport:
    cluster_id: str
    adapter_id: str
    fetched: int = 0
    skipped_fresh: int = 0
    missing: int = 0
    errors: int = 0
    observations: int = 0
    blocked: str | None = None
    pincodes: list[str] = field(default_factory=list)


async def _upsert_listing(
    session: AsyncSession, item: SourceItem, product_id: str, status: MatchStatus
) -> str:
    stmt = insert(PlatformListing).values(
        id=new_id(),
        platform_id=item.platform_id,
        product_id=product_id,
        platform_title=item.title[:500],
        platform_ref=item.platform_ref,
        pack_desc=item.pack_desc,
        match_status=status,
        match_score=1.0 if status is MatchStatus.CONFIRMED else None,
    )
    upsert = stmt.on_conflict_do_update(
        index_elements=[PlatformListing.platform_id, PlatformListing.platform_ref],
        set_={"platform_title": stmt.excluded.platform_title, "pack_desc": stmt.excluded.pack_desc},
    ).returning(PlatformListing.id)
    return (await session.execute(upsert)).scalar_one()


async def _existing_listing(
    session: AsyncSession, platform_id: PlatformId, product_id: str
) -> PlatformListing | None:
    stmt = (
        select(PlatformListing)
        .where(
            PlatformListing.platform_id == platform_id,
            PlatformListing.product_id == product_id,
            PlatformListing.match_status.in_((MatchStatus.AUTO, MatchStatus.CONFIRMED)),
        )
        .order_by(PlatformListing.id)
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def refresh_golden_prices(
    session: AsyncSession,
    runner: AdapterRunner,
    cluster_id: str,
    *,
    adapter_id: str = "mock",
    min_age_minutes: int = 60,
    platforms: tuple[PlatformId, ...] = tuple(PlatformId),
    now: datetime | None = None,
) -> RefreshReport:
    """Fetch each golden product x platform once for the cluster and record the price for
    every pincode in the cluster (a cluster is a ~5 km cell). Items observed less than
    `min_age_minutes` ago are skipped."""
    now = now or datetime.now(UTC)
    report = RefreshReport(cluster_id=cluster_id, adapter_id=adapter_id)
    pins = list(
        (
            await session.execute(
                select(Pincode).where(Pincode.cluster_id == cluster_id).order_by(Pincode.pincode)
            )
        ).scalars()
    )
    if not pins:
        return report
    report.pincodes = [p.pincode for p in pins]
    rep = pins[0]
    products = list(
        (
            await session.execute(select(Product).where(Product.is_golden).order_by(Product.id))
        ).scalars()
    )
    cutoff = now - timedelta(minutes=min_age_minutes)

    try:
        await runner.check(adapter_id, "consumer")
    except AdapterBlocked as exc:
        report.blocked = exc.reason
        return report

    for product in products:
        for platform in platforms:
            listing = await _existing_listing(session, platform, product.id)
            if listing is not None:
                last = await latest_price(session, listing.id, rep.pincode)
                if last is not None and last.observed_at >= cutoff:
                    report.skipped_fresh += 1
                    continue
            try:
                item, status = await _fetch(runner, adapter_id, platform, product, listing, rep)
            except (AdapterBlocked, CircuitOpen) as exc:
                log.warning("refresh_golden_prices stopped: %s", exc)
                report.blocked = getattr(exc, "reason", "circuit_open")
                await session.flush()
                return report
            except Exception:  # noqa: BLE001 - one bad item must not stop the batch
                log.exception("refresh failed for %s on %s", product.id, platform.value)
                report.errors += 1
                continue
            if item is None:
                report.missing += 1
                continue
            report.fetched += 1
            listing_id = await _upsert_listing(session, item, product.id, status)
            for pin in pins:
                session.add(
                    PriceObservation(
                        listing_id=listing_id,
                        pincode=pin.pincode,
                        price_paise=item.price_paise,
                        mrp_paise=item.mrp_paise,
                        in_stock=item.in_stock,
                        observed_at=item.observed_at,
                        source=PriceSource(item.source),
                        source_ref=item.source_ref,
                        confidence=item.confidence,
                        adapter_id=adapter_id,
                    )
                )
                report.observations += 1
    await session.flush()
    return report


async def _fetch(
    runner: AdapterRunner,
    adapter_id: str,
    platform: PlatformId,
    product: Product,
    listing: PlatformListing | None,
    rep: Pincode,
) -> tuple[SourceItem | None, MatchStatus]:
    if adapter_id == "mock":
        ref = MockAdapter.platform_ref(platform, product.id)
        item = await runner.get_item(
            adapter_id, platform, ref, rep.pincode, rep.lat, rep.lng, use="consumer"
        )
        return item, MatchStatus.CONFIRMED  # the mock knows its own product ids
    if listing is not None:
        item = await runner.get_item(
            adapter_id,
            platform,
            listing.platform_ref,
            rep.pincode,
            rep.lat,
            rep.lng,
            use="consumer",
        )
        return item, listing.match_status
    results = await runner.search(
        adapter_id,
        platform,
        f"{product.brand} {product.name}",
        rep.pincode,
        rep.lat,
        rep.lng,
        use="consumer",
    )
    # Unmatched search hits go to the review queue; the matching engine (Prompt 7) decides.
    return (results[0] if results else None), MatchStatus.REVIEW
