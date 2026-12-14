import io
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.import_golden import import_golden
from app.catalog.text import key_variant
from app.db import models as m
from app.db.seed import seed
from app.db.session import get_session
from app.main import create_app
from asli_core.domain import MatchStatus, PlatformId, PriceSource, Unit, new_id

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "golden_sample.csv"
NOW = datetime.now(UTC)


@pytest.fixture
async def catalog(db: AsyncSession) -> AsyncSession:
    await seed(db)
    db.add(m.Pincode(pincode="560034", city="Bengaluru", state="KA", lat=12.93, lng=77.62))
    with FIXTURE.open(newline="") as fh:
        report = await import_golden(db, fh)
    assert report.imported == 50 and report.skipped == []
    return db


@pytest.fixture
async def client(catalog: AsyncSession) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield catalog

    app.dependency_overrides[get_session] = _session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def _product(db: AsyncSession, brand: str, name: str, qty: int) -> m.Product:
    stmt = select(m.Product).where(
        m.Product.brand == brand, m.Product.name == name, m.Product.net_qty == qty
    )
    return (await db.execute(stmt)).scalar_one()


# --- import ------------------------------------------------------------------------------


async def test_golden_import_fills_keys(catalog: AsyncSession) -> None:
    p = await _product(catalog, "Aashirvaad", "Shudh Chakki Atta", 5000)
    assert p.is_golden and p.unit is Unit.G and p.pack_count == 1
    assert p.norm_key == "aashirvaad|shudh chakki atta whole wheat|5000|g|1"
    assert "5kg" in p.search_text
    noodles = (
        await catalog.execute(
            select(m.Product).where(m.Product.pack_count == 4, m.Product.brand == "Maggi")
        )
    ).scalar_one()
    assert noodles.net_qty == Decimal(70)


async def test_golden_import_idempotent(catalog: AsyncSession) -> None:
    with FIXTURE.open(newline="") as fh:
        await import_golden(catalog, fh)
    n = (await catalog.execute(select(func.count()).select_from(m.Product))).scalar_one()
    assert n == 50


async def test_golden_import_reports_bad_rows(db: AsyncSession) -> None:
    csv_text = (
        "brand,name,variant,quantity_text,category,ean\n"
        "Amul,Butter,,100 g,dairy,\n"
        ",NoBrand,,100 g,x,\n"
        "Amul,Mystery,,a handful,dairy,\n"
    )
    report = await import_golden(db, io.StringIO(csv_text))
    assert report.imported == 1
    assert len(report.skipped) == 2 and "line 3" in report.skipped[0]
    with pytest.raises(ValueError, match="missing columns"):
        await import_golden(db, io.StringIO("brand,name\nA,B\n"))


def test_key_variant_drops_brand_words() -> None:
    assert key_variant("Tata", "Tata Salt", "iodised") == "salt iodised"
    assert key_variant("Amul", "Butter", None) == "butter"


# --- search ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("q", "expected_first"),
    [
        ("amul milk", ("Amul", "Gold Full Cream Milk")),
        ("maggi", ("Maggi", "2-Minute Masala Noodles")),
        ("Toor dal", ("Tata Sampann", "Toor Dal")),
    ],
)
async def test_search_relevance(
    client: AsyncClient, q: str, expected_first: tuple[str, str]
) -> None:
    r = await client.get("/v1/catalog/search", params={"q": q})
    assert r.status_code == 200
    results = r.json()["results"]
    assert results, q
    assert (results[0]["brand"], results[0]["name"]) == expected_first


@pytest.mark.parametrize("q", ["atta 5kg", "atta 5 kg", "ATTA 5 Kg"])
async def test_search_atta_5kg(client: AsyncClient, q: str) -> None:
    results = (await client.get("/v1/catalog/search", params={"q": q})).json()["results"]
    assert {(r["brand"], r["net_qty"]) for r in results} == {
        ("Aashirvaad", 5000),
        ("Fortune", 5000),
    }


async def test_search_amul_milk_returns_only_amul_milks(client: AsyncClient) -> None:
    results = (await client.get("/v1/catalog/search", params={"q": "amul milk"})).json()["results"]
    assert {r["brand"] for r in results} == {"Amul"}
    assert all("Milk" in r["name"] for r in results)
    assert len(results) == 3


async def test_search_typo_falls_back_to_fuzzy(client: AsyncClient) -> None:
    results = (await client.get("/v1/catalog/search", params={"q": "aashirvad"})).json()["results"]
    assert results and results[0]["brand"] == "Aashirvaad"


async def test_search_golden_first(client: AsyncClient, catalog: AsyncSession) -> None:
    # A non-golden product that matches the query better than the golden ones.
    catalog.add(
        m.Product(
            brand="Amul",
            name="Amul Milk",
            net_qty=Decimal(500),
            unit=Unit.ML,
            norm_key="amul|milk|500|ml|1",
            search_text="amul milk",
            is_golden=False,
        )
    )
    await catalog.flush()
    results = (await client.get("/v1/catalog/search", params={"q": "amul milk"})).json()["results"]
    assert results[0]["is_golden"] is True
    assert results[-1]["is_golden"] is False and results[-1]["name"] == "Amul Milk"


async def test_search_validation(client: AsyncClient) -> None:
    assert (await client.get("/v1/catalog/search", params={"q": ""})).status_code == 422
    assert (await client.get("/v1/catalog/search", params={"q": "!!!"})).json()["results"] == []
    r = await client.get("/v1/catalog/search", params={"q": "milk", "limit": 1})
    assert len(r.json()["results"]) == 1


# --- prices ------------------------------------------------------------------------------


async def _price(
    db: AsyncSession,
    product: m.Product,
    platform: PlatformId,
    paise: int,
    *,
    minutes_ago: int = 5,
    status: MatchStatus = MatchStatus.CONFIRMED,
    in_stock: bool = True,
) -> None:
    li = m.PlatformListing(
        platform_id=platform,
        product_id=product.id,
        platform_title=f"{product.brand} {product.name}",
        platform_ref=new_id(),
        match_status=status,
    )
    db.add(li)
    await db.flush()
    db.add(
        m.PriceObservation(
            listing_id=li.id,
            pincode="560034",
            price_paise=paise,
            in_stock=in_stock,
            observed_at=NOW - timedelta(minutes=minutes_ago),
            source=PriceSource.MOCK,
            confidence=0.9,
        )
    )
    await db.flush()


async def test_search_and_detail_with_prices(client: AsyncClient, catalog: AsyncSession) -> None:
    atta = await _product(catalog, "Aashirvaad", "Shudh Chakki Atta", 5000)
    await _price(catalog, atta, PlatformId.BLINKIT, 28500)
    await _price(catalog, atta, PlatformId.ZEPTO, 27900)
    await _price(catalog, atta, PlatformId.ZEPTO, 30000, minutes_ago=60)  # older, ignored
    await _price(catalog, atta, PlatformId.JIOMART, 25000, in_stock=False)  # out of stock
    await _price(catalog, atta, PlatformId.BB_NOW, 1000, status=MatchStatus.REVIEW)  # unmatched

    r = await client.get(
        "/v1/catalog/search", params={"q": "aashirvaad atta 5kg", "pincode": "560034"}
    )
    first = r.json()["results"][0]
    assert first["prices"] == {
        "price_min_paise": 27900,
        "price_max_paise": 28500,
        "unit_price_min_paise": 558,
        "unit_price_max_paise": 570,
        "platform_count": 2,
    }
    assert first["unit_basis"] == "per 100 g"

    d = (await client.get(f"/v1/catalog/products/{atta.id}", params={"pincode": "560034"})).json()
    assert {p["platform_id"]: p["price_paise"] for p in d["platform_prices"]} == {
        "blinkit": 28500,
        "zepto": 27900,
        "jiomart": 25000,
    }
    assert len(d["listings"]) == 5
    assert d["prices"]["platform_count"] == 2

    no_pin = (await client.get(f"/v1/catalog/products/{atta.id}")).json()
    assert no_pin["platform_prices"] == [] and no_pin["prices"] is None


async def test_product_404(client: AsyncClient) -> None:
    assert (await client.get(f"/v1/catalog/products/{new_id()}")).status_code == 404
    r = await client.get("/v1/catalog/products/not-a-uuid")
    assert r.status_code == 404 and r.json()["error"]["code"] == "product_not_found"


# --- benchmark ---------------------------------------------------------------------------


async def test_search_under_100ms_on_10k_products(catalog: AsyncSession) -> None:
    from app.catalog.service import search_products

    brands = ["Acme", "Zenith", "Nova", "Orbit", "Prime", "Vega", "Delta", "Sigma", "Kappa", "Omni"]
    nouns = ["Rice", "Dal", "Oil", "Soap", "Biscuits", "Juice", "Chips", "Tea", "Coffee", "Salt"]
    await catalog.execute(
        text(
            """
            INSERT INTO products (id, brand, name, variant, net_qty, unit, pack_count,
                                  is_golden, norm_key, search_text)
            SELECT gen_random_uuid(), b, n || ' ' || g, NULL, 100 + g % 900, 'g', 1, false,
                   'gen|' || g, lower(b || ' ' || n || ' ' || g) || ' ' || (100 + g % 900) || 'g'
            FROM generate_series(1, 10000) g,
                 LATERAL (
                     SELECT (CAST(:brands AS text[]))[1 + g % 10] AS b,
                            (CAST(:nouns AS text[]))[1 + (g / 10) % 10] AS n
                 ) x
            """
        ),
        {"brands": brands, "nouns": nouns},
    )
    await catalog.execute(text("ANALYZE products"))
    for q in ("amul milk", "atta 5kg", "maggi", "zenith rice", "nova"):
        await search_products(catalog, q, 20)  # warm
        start = time.perf_counter()
        for _ in range(5):
            res = await search_products(catalog, q, 20)
        elapsed_ms = (time.perf_counter() - start) * 1000 / 5
        assert res, q
        assert elapsed_ms < 100, f"{q!r} took {elapsed_ms:.1f} ms"
