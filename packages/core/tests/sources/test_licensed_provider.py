import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from asli_core.domain import PlatformId
from asli_core.sources.licensed_provider import LicensedProviderAdapter, ProviderMapping, dig

HERE = Path(__file__).parent
MAPPING = ProviderMapping.load(
    Path(__file__).parents[2] / "asli_core" / "sources" / "provider_mapping.example.yaml"
)


def fixture(name: str) -> Any:
    return json.loads((HERE / "fixtures" / name).read_text())


def make(handler: Any) -> tuple[LicensedProviderAdapter, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def _h(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return handler(req)  # type: ignore[no-any-return]

    client = httpx.AsyncClient(transport=httpx.MockTransport(_h))
    return LicensedProviderAdapter("https://provider.test/", "k-123", MAPPING, client=client), seen


async def test_search_maps_fixture() -> None:
    a, seen = make(lambda req: httpx.Response(200, json=fixture("provider_search_blinkit.json")))
    items = await a.search(PlatformId.BLINKIT, "amul milk", "560034", 12.93456, 77.62)
    assert [i.platform_ref for i in items] == ["bl-10001", "bl-10002"]  # broken record skipped
    first, second = items
    assert first.price_paise == 2900 and first.mrp_paise == 2900 and first.in_stock
    assert first.ean == "8901262010016" and first.pack_desc == "500 ml"
    assert second.price_paise == 5650 and not second.in_stock and second.ean is None
    assert all(i.source == "licensed" and i.source_ref == "req-body-123" for i in items)

    req = seen[0]
    assert req.url.path == "/v1/search"
    assert dict(req.url.params) == {
        "q": "amul milk",
        "platform": "blinkit",
        "lat": "12.9346",
        "lon": "77.6200",
    }
    # Only our provider-issued key is sent; no cookies or platform credentials.
    assert req.headers["X-API-Key"] == "k-123"
    assert "cookie" not in req.headers and "authorization" not in req.headers
    await a.aclose()


async def test_item_maps_fixture_and_header_request_id() -> None:
    def h(req: httpx.Request) -> httpx.Response:
        assert dict(req.url.params)["id"] == "zp-555"
        assert dict(req.url.params)["platform"] == "zepto"
        return httpx.Response(
            200, json=fixture("provider_item_zepto.json"), headers={"X-Request-Id": "hdr-9"}
        )

    a, _ = make(h)
    item = await a.get_item(PlatformId.ZEPTO, "zp-555", "560034", 12.9, 77.6)
    assert item is not None
    assert (item.price_paise, item.mrp_paise, item.ean) == (28500, 31000, None)
    assert item.source_ref == "hdr-9"


async def test_item_404_is_none_and_500_raises() -> None:
    a, _ = make(lambda req: httpx.Response(404, json={}))
    assert await a.get_item(PlatformId.ZEPTO, "x", "560034", 0, 0) is None
    b, _ = make(lambda req: httpx.Response(500, json={}))
    with pytest.raises(httpx.HTTPStatusError):
        await b.get_item(PlatformId.ZEPTO, "x", "560034", 0, 0)
    c, _ = make(lambda req: httpx.Response(200, json={"data": {}}))
    assert await c.get_item(PlatformId.ZEPTO, "x", "560034", 0, 0) is None


def test_mapping_and_config_errors() -> None:
    assert MAPPING.provider_platform(PlatformId.INSTAMART) == "swiggy_instamart"
    partial = MAPPING.model_copy(update={"platforms": {"blinkit": PlatformId.BLINKIT}})
    with pytest.raises(KeyError):
        partial.provider_platform(PlatformId.ZEPTO)
    with pytest.raises(ValueError):
        LicensedProviderAdapter("", "k", MAPPING)
    assert dig({"a": {"b": 1}}, "a.b") == 1
    assert dig({"a": 1}, "a.b") is None
    assert dig({}, None) is None


async def test_paise_price_unit() -> None:
    m = MAPPING.model_copy(update={"price_unit": "paise"})
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json=fixture("provider_item_zepto.json"))
        )
    )
    a = LicensedProviderAdapter("https://p.test", "k", m, client=client)
    item = await a.get_item(PlatformId.ZEPTO, "zp-555", "560034", 0, 0)
    assert item is not None and item.price_paise == 285
