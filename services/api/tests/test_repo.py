from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models as m
from app.db.repo import active_fee_rule_set, latest_price, latest_prices
from app.db.seed import seed
from asli_core.domain import FeeRuleStatus, PlatformId, PriceSource, Unit

T0 = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)


@pytest.fixture
async def listings(db: AsyncSession) -> list[m.PlatformListing]:
    await seed(db)
    db.add_all(
        [
            m.Pincode(pincode="560034", city="Bengaluru", state="KA", lat=12.93, lng=77.62),
            m.Pincode(pincode="560001", city="Bengaluru", state="KA", lat=12.97, lng=77.59),
        ]
    )
    p = m.Product(brand="Maggi", name="Noodles", net_qty=Decimal("70"), unit=Unit.G, norm_key="k")
    db.add(p)
    await db.flush()
    ls = [
        m.PlatformListing(
            platform_id=pid, product_id=p.id, platform_title="Maggi", platform_ref="r"
        )
        for pid in (PlatformId.BLINKIT, PlatformId.ZEPTO)
    ]
    db.add_all(ls)
    await db.flush()
    return ls


def _obs(listing_id: str, minutes: int, price: int, pincode: str = "560034") -> Any:
    return m.PriceObservation(
        listing_id=listing_id,
        pincode=pincode,
        price_paise=price,
        in_stock=True,
        observed_at=T0 + timedelta(minutes=minutes),
        source=PriceSource.MOCK,
        confidence=0.9,
    )


async def test_latest_price_returns_newest(
    db: AsyncSession, listings: list[m.PlatformListing]
) -> None:
    a, b = listings
    db.add_all(
        [
            _obs(a.id, 0, 1400),
            _obs(a.id, 90, 1500),  # newest at 560034
            _obs(a.id, 30, 1450),
            _obs(a.id, 120, 9999, pincode="560001"),  # newer but other pincode
            _obs(b.id, 10, 1300),
        ]
    )
    await db.flush()
    got = await latest_price(db, a.id, "560034")
    assert got is not None and got.price_paise == 1500
    assert await latest_price(db, a.id, "110001") is None

    many = await latest_prices(db, [a.id, b.id], "560034")
    assert {k: v.price_paise for k, v in many.items()} == {a.id: 1500, b.id: 1300}
    assert await latest_prices(db, [], "560034") == {}


def _rs(version: str, **kw: Any) -> m.FeeRuleSet:
    base: dict[str, Any] = {
        "platform_id": PlatformId.BLINKIT,
        "version": version,
        "config": {},
        "status": FeeRuleStatus.ACTIVE,
        "effective_from": T0 - timedelta(days=10),
        "author": "t",
    }
    base.update(kw)
    return m.FeeRuleSet(**base)


async def test_active_fee_rule_set_scope_precedence(
    db: AsyncSession, listings: list[m.PlatformListing]
) -> None:
    db.add_all(
        [
            _rs("2026-11-01.1"),  # national
            _rs("2026-11-01.2", scope_city="Bengaluru"),
            _rs("2026-11-01.3", scope_city="Bengaluru", scope_pincodes=["560034"]),
            _rs("2026-11-01.4", status=FeeRuleStatus.DRAFT, scope_pincodes=["560001"]),
            _rs("2026-11-01.5", scope_city="Mumbai"),
            _rs(
                "2026-12-20.1", scope_city="Delhi", effective_from=T0 + timedelta(days=6)
            ),  # future
        ]
    )
    await db.flush()

    async def pick(pincode: str, city: str, at: datetime = T0) -> str | None:
        rs = await active_fee_rule_set(db, PlatformId.BLINKIT, pincode, city, at)
        return rs.version if rs else None

    assert await pick("560034", "Bengaluru") == "2026-11-01.3"  # pincode beats city
    assert await pick("560001", "Bengaluru") == "2026-11-01.2"  # draft ignored -> city
    assert await pick("110001", "Delhi") == "2026-11-01.1"  # national fallback
    assert await pick("110001", "Delhi", T0 + timedelta(days=7)) == "2026-12-20.1"
    assert await active_fee_rule_set(db, PlatformId.ZEPTO, "560034", "Bengaluru", T0) is None
