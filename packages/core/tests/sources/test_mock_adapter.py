from datetime import UTC, date, datetime

from asli_core.domain import PlatformId
from asli_core.sources.base import DataSourceAdapter
from asli_core.sources.mock import MockAdapter, MockProduct

PRODUCTS = [
    MockProduct(f"p{i}", f"Product {i}", "500 g", search_text=f"brand product {i} 500g")
    for i in range(400)
]


def adapter(day: date = date(2026, 12, 14)) -> MockAdapter:
    return MockAdapter(PRODUCTS, today=lambda: day, now=lambda: datetime(2026, 12, 14, tzinfo=UTC))


async def test_mock_is_a_data_source_adapter() -> None:
    assert isinstance(adapter(), DataSourceAdapter)


async def test_deterministic_same_day() -> None:
    a, b = adapter(), adapter()
    ref = MockAdapter.platform_ref(PlatformId.ZEPTO, "p1")
    x = await a.get_item(PlatformId.ZEPTO, ref, "560034", 0, 0)
    y = await b.get_item(PlatformId.ZEPTO, ref, "560034", 0, 0)
    assert x is not None and x == y
    assert x.price_paise % 100 == 0 and x.mrp_paise is not None and x.mrp_paise >= x.price_paise


async def test_changes_across_days_and_platforms() -> None:
    ref_z = MockAdapter.platform_ref(PlatformId.ZEPTO, "p1")
    ref_d = MockAdapter.platform_ref(PlatformId.DMART_READY, "p1")
    prices = set()
    for d in range(1, 8):
        item = await adapter(date(2026, 12, d)).get_item(PlatformId.ZEPTO, ref_z, "560034", 0, 0)
        assert item is not None
        prices.add(item.price_paise)
    assert len(prices) > 1
    z = await adapter().get_item(PlatformId.ZEPTO, ref_z, "560034", 0, 0)
    d_ = await adapter().get_item(PlatformId.DMART_READY, ref_d, "560034", 0, 0)
    assert z and d_ and z.price_paise != d_.price_paise


async def test_stockout_rate_about_five_percent() -> None:
    a = adapter()
    items = [
        await a.get_item(p, MockAdapter.platform_ref(p, prod.product_id), "560034", 0, 0)
        for p in PlatformId
        for prod in PRODUCTS
    ]
    out = sum(1 for i in items if i is not None and not i.in_stock) / len(items)
    assert 0.03 < out < 0.07


async def test_search_and_unknown_refs() -> None:
    a = adapter()
    hits = await a.search(PlatformId.BLINKIT, "Product 12", "560034", 0, 0)
    assert hits and hits[0].platform_ref == "mock-blinkit-p12"
    assert len(hits) <= 20
    assert await a.search(PlatformId.BLINKIT, "", "560034", 0, 0) == []
    assert await a.get_item(PlatformId.BLINKIT, "mock-zepto-p1", "560034", 0, 0) is None
    assert await a.get_item(PlatformId.BLINKIT, "mock-blinkit-nope", "560034", 0, 0) is None
