"""Prompt 7: matching against the golden catalogue, review queue, decisions, reports."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.import_golden import import_golden
from app.config import get_settings
from app.db import models as m
from app.db.seed import seed
from app.db.session import get_session
from app.location.import_pincodes import import_pincodes
from app.main import create_app
from app.matching.service import comparable_substitutes, match_listing, rebuild_embeddings
from asli_core.domain import MatchStatus, PlatformId, PriceSource
from asli_core.matching.embed import HashingEncoder

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ADMIN = {"X-Admin-Token": "test-admin-token"}
DEVICE = {"X-Device-Id": "matching-test-device-01"}


@pytest.fixture
async def catalog(db: AsyncSession) -> AsyncSession:
    await seed(db)
    with (FIXTURES / "golden_sample.csv").open(newline="") as fh:
        await import_golden(db, fh)
    with (FIXTURES / "pincodes_sample.csv").open(newline="") as fh:
        await import_pincodes(db, fh)
    await rebuild_embeddings(db, HashingEncoder())
    return db


@pytest.fixture
async def client(
    catalog: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setattr(get_settings(), "admin_api_token", "test-admin-token")
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield catalog

    app.dependency_overrides[get_session] = _session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def _listing(
    db: AsyncSession, title: str, platform: PlatformId = PlatformId.BLINKIT
) -> m.PlatformListing:
    li = m.PlatformListing(platform_id=platform, platform_ref=f"t:{title}", platform_title=title)
    db.add(li)
    await db.flush()
    return li


async def _product(db: AsyncSession, brand: str, name: str, qty: int) -> m.Product:
    p = await db.scalar(
        select(m.Product).where(
            m.Product.brand == brand, m.Product.name == name, m.Product.net_qty == qty
        )
    )
    assert p is not None
    return p


async def test_embeddings_built(catalog: AsyncSession) -> None:
    missing = await catalog.scalar(select(m.Product.id).where(m.Product.embedding.is_(None)))
    assert missing is None
    assert await rebuild_embeddings(catalog, HashingEncoder()) == 0  # only missing ones


async def test_1l_never_auto_matches_500ml(catalog: AsyncSession) -> None:
    li = await _listing(catalog, "Amul Taaza Toned Milk 1 L")
    out = await match_listing(catalog, str(li.id), HashingEncoder())
    one_litre = await _product(catalog, "Amul", "Taaza Toned Milk", 1000)
    assert out.result is not None and out.result.status == "auto"
    assert li.product_id == one_litre.id and li.match_status == MatchStatus.AUTO

    # With the 1 L product gone, the 500 ml one must not be auto-matched.
    li2 = await _listing(catalog, "Amul Taaza Toned Milk 1 Litre Pouch", PlatformId.ZEPTO)
    one_litre.brand = "Archived"
    await catalog.flush()
    out = await match_listing(catalog, str(li2.id), HashingEncoder())
    assert out.result is not None and out.result.status == "none" and li2.product_id is None


async def test_review_and_manual_decisions_stick(
    client: AsyncClient, catalog: AsyncSession
) -> None:
    li = await _listing(catalog, "Maggi 2-Minute Masala Noodles 280 g")
    await match_listing(catalog, str(li.id), HashingEncoder())
    assert li.match_status == MatchStatus.REVIEW and li.product_id is not None

    r = await client.get("/v1/admin/matching/review")
    assert r.status_code == 401
    r = await client.get("/v1/admin/matching/review?page_size=10", headers=ADMIN)
    assert r.status_code == 200
    body = r.json()
    item = next(i for i in body["items"] if i["listing_id"] == str(li.id))
    assert item["proposed"]["pack_count"] == 4 and body["total"] >= 1

    r = await client.post(
        f"/v1/admin/matching/{li.id}/decide", json={"action": "confirm"}, headers=ADMIN
    )
    assert r.status_code == 200 and r.json()["match_status"] == "confirmed"
    out = await match_listing(catalog, str(li.id), HashingEncoder())
    assert out.skipped == "manual_decision"
    audit = await catalog.scalar(
        select(m.AuditLog).where(
            m.AuditLog.entity_id == str(li.id), m.AuditLog.action == "matching.confirm"
        )
    )
    assert audit is not None and audit.diff["after"]["status"] == "confirmed"

    r = await client.post(
        f"/v1/admin/matching/{li.id}/decide", json={"action": "reject"}, headers=ADMIN
    )
    assert r.json() == {"listing_id": str(li.id), "match_status": "rejected", "product_id": None}

    maggi1 = await _product(catalog, "Maggi", "2-Minute Masala Noodles", 70)
    r = await client.post(
        f"/v1/admin/matching/{li.id}/decide",
        json={"action": "reassign", "product_id": str(maggi1.id)},
        headers=ADMIN,
    )
    assert r.json()["product_id"] == str(maggi1.id)
    r = await client.post(
        f"/v1/admin/matching/{li.id}/decide", json={"action": "reassign"}, headers=ADMIN
    )
    assert r.status_code == 422


async def test_user_report_moves_back_to_review(client: AsyncClient, catalog: AsyncSession) -> None:
    li = await _listing(catalog, "Amul Gold Full Cream Milk 500 ml", PlatformId.ZEPTO)
    await match_listing(catalog, str(li.id), HashingEncoder())
    assert li.match_status == MatchStatus.AUTO
    r = await client.post(
        "/v1/matching/report",
        json={
            "product_id": str(li.product_id),
            "platform_id": "zepto",
            "reason": "it's toned milk",
        },
        headers=DEVICE,
    )
    assert r.status_code == 200 and r.json() == {"moved_to_review": 1}
    await catalog.refresh(li)
    assert li.match_status == MatchStatus.REVIEW
    r = await client.post(
        "/v1/matching/report",
        json={"listing_id": "x", "product_id": "y", "platform_id": "zepto", "reason": "r"},
        headers=DEVICE,
    )
    assert r.status_code == 422


async def test_substitutes(client: AsyncClient, catalog: AsyncSession) -> None:
    now = datetime.now(UTC)
    taaza = await _product(catalog, "Amul", "Taaza Toned Milk", 500)
    gold = await _product(catalog, "Amul", "Gold Full Cream Milk", 500)
    md = await _product(catalog, "Mother Dairy", "Toned Milk", 500)
    for p, price in ((taaza, 2700), (gold, 3400), (md, 2800)):
        li = m.PlatformListing(
            platform_id=PlatformId.BLINKIT,
            platform_ref=f"sub:{p.id}",
            platform_title=p.name,
            product_id=p.id,
            match_status=MatchStatus.AUTO,
        )
        catalog.add(li)
        await catalog.flush()
        catalog.add(
            m.PriceObservation(
                listing_id=li.id,
                pincode="560034",
                price_paise=price,
                in_stock=True,
                observed_at=now,
                source=PriceSource.MOCK,
                confidence=0.9,
            )
        )
    await catalog.flush()
    subs = await comparable_substitutes(catalog, str(taaza.id), PlatformId.BLINKIT, "560034")
    assert [s.product.id for s in subs][:2] == [str(md.id), str(gold.id)]
    r = await client.get(
        f"/v1/catalog/products/{taaza.id}/substitutes?platform=blinkit&pincode=560034"
    )
    assert r.status_code == 200
    first = r.json()[0]
    assert first["product_id"] == str(md.id) and first["is_identical"] is False
    assert first["unit_price_paise"] == 560
