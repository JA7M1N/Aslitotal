"""evaluate_alerts: hourly, against the newest observations."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.service import USABLE_MATCH, PlatformPrice, latest_platform_prices
from app.compare.service import product_title, unit_basis
from app.db.models import (
    Alert,
    NotificationLog,
    PlatformListing,
    PriceObservation,
    Product,
    PushToken,
)
from app.savings.push import PushMessage, PushSender
from asli_core.domain import PlatformId
from asli_core.optimiser.types import PLATFORM_NAMES
from asli_core.savings import alert_message, check_alert, thirty_day_low

FRESH_FOR = timedelta(hours=48)  # older prices don't trigger alerts


@dataclass
class AlertsReport:
    checked: int = 0
    notified: list[str] = field(default_factory=list)


def _best(prices: list[PlatformPrice], now: datetime) -> PlatformPrice | None:
    fresh = [p for p in prices if p.in_stock and now - p.observed_at <= FRESH_FOR]
    return min(fresh, key=lambda p: (p.price_paise, p.platform_id), default=None)


async def _low_30d(
    session: AsyncSession, product_id: str, platform: str, pincode: str, now: datetime
) -> int | None:
    rows = await session.execute(
        select(PriceObservation.observed_at, PriceObservation.price_paise)
        .join(PlatformListing, PlatformListing.id == PriceObservation.listing_id)
        .where(
            PlatformListing.product_id == product_id,
            PlatformListing.platform_id == PlatformId(platform),
            PlatformListing.match_status.in_(USABLE_MATCH),
            PriceObservation.pincode == pincode,
            PriceObservation.observed_at >= now - timedelta(days=30),
        )
    )
    return thirty_day_low([(at, int(p)) for at, p in rows], now)


async def evaluate_alerts(
    session: AsyncSession, sender: PushSender, now: datetime | None = None
) -> AlertsReport:
    now = now or datetime.now(UTC)
    report = AlertsReport()
    alerts = list(await session.scalars(select(Alert).where(Alert.active).with_for_update()))
    by_pin: dict[str, list[Alert]] = defaultdict(list)
    for a in alerts:
        by_pin[a.pincode].append(a)
    for pincode, group in by_pin.items():
        products = list(
            await session.scalars(
                select(Product).where(Product.id.in_({a.product_id for a in group}))
            )
        )
        by_id = {p.id: p for p in products}
        prices = await latest_platform_prices(session, products, pincode)
        for a in group:
            report.checked += 1
            best = _best(prices.get(a.product_id, []), now)
            check = check_alert(
                price_paise=best.price_paise if best else None,
                unit_price_paise=best.unit_price_paise if best else None,
                target_price_paise=a.target_price_paise,
                target_unit_price_paise=a.target_unit_price_paise,
                was_met=a.condition_met,
                last_notified_at=a.last_notified_at,
                now=now,
            )
            a.condition_met = check.condition_met
            if not check.notify or best is None:
                continue
            p = by_id[a.product_id]
            low = await _low_30d(session, a.product_id, best.platform_id, pincode, now)
            by_unit = a.target_price_paise is None
            body = alert_message(
                product_title(p),
                PLATFORM_NAMES.get(best.platform_id, best.platform_id),
                best.unit_price_paise if by_unit else best.price_paise,
                (a.target_unit_price_paise if by_unit else a.target_price_paise) or 0,
                best.mrp_paise,
                low,
                unit_basis=unit_basis(p) if by_unit else None,
            )
            tokens = list(
                await session.scalars(select(PushToken.token).where(PushToken.user_id == a.user_id))
            )
            await sender.send(
                [
                    PushMessage(t, "Price alert", body, {"type": "price_alert", "alert_id": a.id})
                    for t in tokens
                ]
            )
            a.last_notified_at = now
            session.add(
                NotificationLog(user_id=a.user_id, kind="price_alert", ref=f"{a.id}:{now:%Y%m%d%H}")
            )
            report.notified.append(str(a.id))
    await session.flush()
    return report
