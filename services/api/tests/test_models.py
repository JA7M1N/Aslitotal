"""Create / read / constraint tests for each table group."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError, StatementError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models as m
from app.db.seed import seed
from asli_core.domain import (
    ConsentPurpose,
    CoverageStatus,
    FeeRuleStatus,
    Membership,
    PlatformId,
    PriceSource,
    QuoteOptionKind,
    Unit,
)

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=UTC)


async def expect_violation(db: AsyncSession, *objs: Any) -> None:
    """Adding `objs` must fail at the database; the outer test transaction survives."""
    with pytest.raises((IntegrityError, DBAPIError, StatementError)):
        async with db.begin_nested():
            db.add_all(objs)
            await db.flush()


@pytest.fixture
async def base(db: AsyncSession) -> dict[str, Any]:
    await seed(db)
    user = m.User(auth_provider="google", auth_sub="sub-1")
    pin = m.Pincode(pincode="560034", city="Bengaluru", state="Karnataka", lat=12.93, lng=77.62)
    product = m.Product(
        brand="Amul",
        name="Taaza Toned Milk",
        variant="toned",
        net_qty=Decimal("500"),
        unit=Unit.ML,
        pack_count=1,
        category="dairy",
        is_golden=True,
        norm_key="amul|toned|500|ml|1",
    )
    db.add_all([user, pin, product])
    await db.flush()
    listing = m.PlatformListing(
        platform_id=PlatformId.BLINKIT,
        product_id=product.id,
        platform_title="Amul Taaza Toned Fresh Milk 500 ml",
        platform_ref="bl-123",
    )
    db.add(listing)
    await db.flush()
    return {"user": user, "pin": pin, "product": product, "listing": listing}


# --- users / consent / households --------------------------------------------------------


async def test_users_consents_households(db: AsyncSession, base: dict[str, Any]) -> None:
    user = base["user"]
    assert len(user.id) == 36 and user.id[14] == "7"  # UUIDv7 string
    db.add_all(
        [
            m.Consent(
                user_id=user.id,
                purpose=ConsentPurpose.CONTRIBUTE_PRICES,
                version="v1",
                granted=True,
            ),
            m.Household(owner_user_id=user.id, name="Home"),
            m.UserMembership(
                user_id=user.id, platform_id=PlatformId.ZEPTO, membership=Membership.ZEPTO_CLUB
            ),
        ]
    )
    await db.flush()
    consent = (await db.execute(select(m.Consent))).scalar_one()
    assert consent.purpose is ConsentPurpose.CONTRIBUTE_PRICES
    assert consent.ts is not None
    hh = (await db.execute(select(m.Household))).scalar_one()
    assert hh.plan == "free"

    await expect_violation(db, m.User(auth_provider="google", auth_sub="sub-1"))  # duplicate sub
    await expect_violation(
        db, m.Consent(user_id=m.new_id(), purpose="analytics", version="v1", granted=True)
    )  # unknown user


async def test_membership_enum_rejects_unknown_value(
    db: AsyncSession, base: dict[str, Any]
) -> None:
    await expect_violation(
        db,
        m.UserMembership(
            user_id=base["user"].id, platform_id=PlatformId.ZEPTO, membership="gold_pass"
        ),
    )


# --- location ----------------------------------------------------------------------------


async def test_location_tables(db: AsyncSession, base: dict[str, Any]) -> None:
    db.add_all(
        [
            m.Address(
                user_id=base["user"].id,
                pincode="560034",
                lat_r=Decimal("12.935"),
                lng_r=Decimal("77.624"),
                label="Home",
            ),
            m.PlatformCoverage(
                platform_id=PlatformId.BLINKIT,
                pincode="560034",
                status=CoverageStatus.SERVICEABLE,
                observed_at=NOW,
                source="manual",
            ),
        ]
    )
    await db.flush()
    addr = (await db.execute(select(m.Address))).scalar_one()
    assert addr.lat_r == Decimal("12.935")

    await expect_violation(
        db, m.Pincode(pincode="012345", city="X", state="Y", lat=1.0, lng=1.0)
    )  # leading zero is not a valid Indian pincode
    await expect_violation(db, m.Pincode(pincode="110001", city="X", state="Y", lat=95.0, lng=1.0))
    await expect_violation(
        db,
        m.Address(user_id=base["user"].id, pincode="999999"),  # pincode not imported
    )


# --- catalogue and prices ----------------------------------------------------------------


async def test_product_embedding_roundtrip(db: AsyncSession, base: dict[str, Any]) -> None:
    product = base["product"]
    product.embedding = [0.0] * 383 + [1.0]
    await db.flush()
    got = (
        await db.execute(
            select(m.Product)
            .where(m.Product.id == product.id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    assert got.embedding is not None and len(got.embedding) == 384
    assert got.unit is Unit.ML

    await expect_violation(
        db,
        m.Product(
            brand="X", name="Y", net_qty=Decimal("0"), unit=Unit.G, norm_key="x"
        ),  # net_qty must be > 0
    )


async def test_listing_unique_per_platform_ref(db: AsyncSession, base: dict[str, Any]) -> None:
    await expect_violation(
        db,
        m.PlatformListing(
            platform_id=PlatformId.BLINKIT, platform_title="dup", platform_ref="bl-123"
        ),
    )
    # Same ref on a different platform is fine.
    db.add(
        m.PlatformListing(platform_id=PlatformId.ZEPTO, platform_title="ok", platform_ref="bl-123")
    )
    await db.flush()


def _obs(listing_id: str, **kw: Any) -> m.PriceObservation:
    defaults: dict[str, Any] = {
        "listing_id": listing_id,
        "pincode": "560034",
        "price_paise": 2900,
        "in_stock": True,
        "observed_at": NOW,
        "source": PriceSource.MOCK,
        "confidence": 0.9,
    }
    defaults.update(kw)
    return m.PriceObservation(**defaults)


async def test_price_observation_constraints(db: AsyncSession, base: dict[str, Any]) -> None:
    lid = base["listing"].id
    db.add(_obs(lid))
    await db.flush()
    await expect_violation(db, _obs(lid, price_paise=-1))
    await expect_violation(db, _obs(lid, confidence=1.5))
    await expect_violation(db, _obs(lid, source="scraped"))


# --- fees --------------------------------------------------------------------------------


def _rule_set(**kw: Any) -> m.FeeRuleSet:
    defaults: dict[str, Any] = {
        "platform_id": PlatformId.BLINKIT,
        "version": "2026-11-15.1",
        "config": {"fees": []},
        "status": FeeRuleStatus.ACTIVE,
        "effective_from": NOW - timedelta(days=30),
        "author": "test",
    }
    defaults.update(kw)
    return m.FeeRuleSet(**defaults)


async def test_fee_tables(db: AsyncSession, base: dict[str, Any]) -> None:
    db.add(_rule_set())
    await db.flush()
    rs = (await db.execute(select(m.FeeRuleSet))).scalar_one()
    assert rs.scope_city == "*" and rs.scope_pincodes == []

    await expect_violation(db, _rule_set())  # same platform+version
    await expect_violation(
        db, _rule_set(version="2026-11-15.2", effective_to=NOW - timedelta(days=60))
    )

    v = m.Verification(user_id=base["user"].id, platform_id=PlatformId.BLINKIT)
    db.add(v)
    await db.flush()
    db.add(
        m.FeeObservation(
            platform_id=PlatformId.BLINKIT,
            pincode="560034",
            fee_type="handling",
            amount_paise=900,
            cart_subtotal_paise=25000,
            observed_local_time="23:30",
            condition_tags=["late_night"],
            verification_id=v.id,
            observed_at=NOW,
        )
    )
    await db.flush()
    fo = (await db.execute(select(m.FeeObservation))).scalar_one()
    assert fo.condition_tags == ["late_night"]


# --- carts and quotes --------------------------------------------------------------------


async def test_carts_and_quotes(db: AsyncSession, base: dict[str, Any]) -> None:
    cart = m.Cart(user_id=base["user"].id, pincode="560034", name="Weekly", is_regular=True)
    db.add(cart)
    await db.flush()
    db.add(m.CartItem(cart_id=cart.id, product_id=base["product"].id, qty=2))
    quote = m.Quote(cart_id=cart.id, user_id=base["user"].id, pincode="560034", context={})
    db.add(quote)
    await db.flush()
    opt = m.QuoteOption(
        quote_id=quote.id,
        kind=QuoteOptionKind.SINGLE,
        platforms=["blinkit"],
        subtotal_paise=5800,
        fees=[{"fee_id": "delivery", "expected": 3000}],
        total_min=8800,
        total_expected=9700,
        total_max=10300,
        confidence=0.8,
        missing=[],
        rank=1,
    )
    db.add(opt)
    await db.flush()
    got = (await db.execute(select(m.QuoteOption))).scalar_one()
    assert got.fees[0]["fee_id"] == "delivery"

    await expect_violation(
        db, m.CartItem(cart_id=cart.id, product_id=m.new_id(), qty=1)
    )  # unknown product
    cart2 = m.Cart(pincode="560034")
    db.add(cart2)
    await db.flush()
    await expect_violation(db, m.CartItem(cart_id=cart2.id, product_id=base["product"].id, qty=0))
    await expect_violation(
        db,
        m.QuoteOption(
            quote_id=quote.id,
            kind=QuoteOptionKind.SINGLE,
            platforms=["zepto"],
            subtotal_paise=1,
            total_min=500,
            total_expected=400,
            total_max=600,
            confidence=0.5,
            rank=2,
        ),
    )


# --- verification, accuracy, savings, alerts ---------------------------------------------


async def test_trust_and_retention_tables(db: AsyncSession, base: dict[str, Any]) -> None:
    uid = base["user"].id
    db.add_all(
        [
            m.AccuracyStat(
                platform_id=PlatformId.ZEPTO,
                pincode_cluster="tdr1v",
                time_band="late",
                window_days=30,
                n=25,
                pct_within_1000=0.88,
                mae_paise=650,
                bias_paise=-120,
                computed_at=NOW,
            ),
            m.SavingsLedger(user_id=uid, month="2026-12", fees_paid_paise=12000),
            m.Alert(
                user_id=uid,
                product_id=base["product"].id,
                pincode="560034",
                target_price_paise=2500,
            ),
        ]
    )
    await db.flush()
    assert (await db.execute(select(m.Alert.active))).scalar_one() is True

    await expect_violation(db, m.SavingsLedger(user_id=uid, month="2026-12"))
    await expect_violation(
        db, m.Alert(user_id=uid, product_id=base["product"].id, pincode="560034")
    )  # needs a target


# --- monetisation and B2B ----------------------------------------------------------------


async def test_monetisation_and_b2b(db: AsyncSession, base: dict[str, Any]) -> None:
    org = m.B2BOrg(name="Brand Co")
    db.add(org)
    await db.flush()
    db.add_all(
        [
            m.AffiliateClick(platform_id=PlatformId.ZEPTO, click_ref="c1"),
            m.AffiliateConversion(
                network="cuelinks",
                transaction_id="t1",
                click_ref="c1",
                amount_paise=5000,
                status="ok",
            ),
            m.SponsoredPlacement(
                brand="Amul",
                product_id=base["product"].id,
                slot="search_top",
                starts_at=NOW,
                ends_at=NOW + timedelta(days=7),
            ),
            m.B2BApiKey(org_id=org.id, key_hash="h1", scopes=["prices"]),
            m.B2BWatchlist(org_id=org.id, product_ids=[base["product"].id], pincodes=["560034"]),
        ]
    )
    await db.flush()
    sp = (await db.execute(select(m.SponsoredPlacement))).scalar_one()
    assert sp.label_text == "Sponsored"

    await expect_violation(db, m.AffiliateClick(platform_id=PlatformId.ZEPTO, click_ref="c1"))
    await expect_violation(db, m.B2BApiKey(org_id=org.id, key_hash="h1"))
    await expect_violation(
        db,
        m.SponsoredPlacement(
            brand="X", product_id=base["product"].id, slot="s", starts_at=NOW, ends_at=NOW
        ),
    )


# --- governance + seed -------------------------------------------------------------------


async def test_governance_tables(db: AsyncSession, base: dict[str, Any]) -> None:
    db.add(m.AuditLog(actor="admin", action="publish", entity="fee_rule_sets", diff={"a": 1}))
    await db.flush()
    await expect_violation(
        db,
        m.DataSourceFlags(adapter_id="bad", max_rps=1, allowed_uses=["resale"], updated_by="t"),
    )
    await expect_violation(db, m.DataSourceFlags(adapter_id="bad2", max_rps=0, updated_by="t"))


async def _count(db: AsyncSession, model: type[m.Base]) -> int:
    return (await db.execute(select(func.count()).select_from(model))).scalar_one()


async def test_seed_is_idempotent(db: AsyncSession) -> None:
    await seed(db)
    await seed(db)
    assert await _count(db, m.Platform) == 8
    flags = {f.adapter_id: f for f in (await db.execute(select(m.DataSourceFlags))).scalars()}
    assert set(flags) == {"mock", "licensed_provider"}
    assert flags["mock"].enabled and sorted(flags["mock"].allowed_uses) == ["b2b", "consumer"]
    assert not flags["licensed_provider"].enabled


async def test_seed_keeps_admin_edits(db: AsyncSession) -> None:
    await seed(db)
    p = await db.get(m.Platform, PlatformId.ZEPTO)
    assert p is not None
    p.affiliate_network = "cuelinks"
    await db.flush()
    await seed(db)
    await db.refresh(p)
    assert p.affiliate_network == "cuelinks"
