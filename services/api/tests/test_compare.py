"""Prompt 10: auth, carts, memberships, POST /v1/compare and GET /v1/quotes/{id}."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.import_golden import import_golden
from app.config import Settings, get_settings
from app.db import models as m
from app.db.seed import seed
from app.db.session import get_session
from app.errors import ApiError
from app.fees.store import sync_configs_from_disk
from app.jobs import get_job_queue
from app.location.import_pincodes import import_pincodes
from app.main import create_app
from app.redis_client import get_redis
from app.sources.refresh import refresh_golden_prices
from app.sources.registry import build_adapters
from app.tokens import GoogleIdentity, get_google_verifier, issue_tokens
from asli_core.domain import CoverageStatus, PlatformId
from tests.test_sources_refresh import CLUSTER, runner_for

FIX = Path(__file__).resolve().parents[1] / "fixtures"
PIN = "560034"


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue(self, function: str, *args: Any) -> None:
        self.jobs.append((function, args))


class FakeGoogle:
    def verify(self, id_token: str) -> GoogleIdentity:
        if not id_token.startswith("good-google-token-"):
            raise ApiError(401, "invalid_google_token", "Google sign-in failed")
        return GoogleIdentity(sub=id_token.removeprefix("good-google-token-"), email_verified=True)


async def _clear_redis() -> None:
    r = get_redis()
    for pattern in ("fees:active:*", "compare:*", "rl:*"):
        keys = [k async for k in r.scan_iter(pattern)]
        if keys:
            await r.delete(*keys)


@pytest.fixture
async def catalog(db: AsyncSession) -> AsyncSession:
    await seed(db)
    with (FIX / "pincodes_sample.csv").open(newline="") as fh:
        await import_pincodes(db, fh)
    with (FIX / "golden_sample.csv").open(newline="") as fh:
        await import_golden(db, fh)
    await sync_configs_from_disk(db)
    await _clear_redis()
    return db


@pytest.fixture
async def priced(catalog: AsyncSession) -> AsyncSession:
    adapters = await build_adapters(catalog, Settings(environment="test"))
    report = await refresh_golden_prices(catalog, runner_for(catalog, adapters), CLUSTER)
    assert report.fetched > 0 and report.blocked is None
    return catalog


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


async def _client(db: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_google_verifier] = FakeGoogle
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


@pytest.fixture
async def client(priced: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    async for c in _client(priced, queue):
        yield c


@pytest.fixture
async def bare_client(catalog: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    """Catalogue and fee rules but no prices."""
    async for c in _client(catalog, queue):
        yield c


async def _auth(c: AsyncClient, device: str = "compare-test-device-0001") -> dict[str, str]:
    r = await c.post("/v1/auth/device", json={"device_id": device})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _pid(db: AsyncSession, brand: str, name: str, qty: int) -> str:
    pid = await db.scalar(
        select(m.Product.id).where(
            m.Product.brand == brand, m.Product.name == name, m.Product.net_qty == qty
        )
    )
    assert pid is not None
    return str(pid)


async def _items(db: AsyncSession) -> list[dict[str, Any]]:
    return [
        {"product_id": await _pid(db, "Amul", "Taaza Toned Milk", 500), "qty": 2},
        {"product_id": await _pid(db, "Aashirvaad", "Shudh Chakki Atta", 5000), "qty": 1},
        {"product_id": await _pid(db, "Amul", "Butter", 100), "qty": 1},
    ]


# --- compare ------------------------------------------------------------------------------


async def test_compare_happy_path_persists_quote(
    client: AsyncClient, priced: AsyncSession, queue: FakeQueue
) -> None:
    h = await _auth(client)
    body = {"items": await _items(priced), "pincode": PIN, "local_time": "12:00"}
    r = await client.post("/v1/compare", json=body, headers=h)
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["disclaimer"].endswith("Not affiliated with any platform.")
    opts = q["options"]
    ranked = [o for o in opts if o["rank"] is not None]
    assert [o["rank"] for o in ranked] == list(range(1, len(ranked) + 1))
    assert len(ranked) >= 2
    totals = [o["total_expected"] for o in ranked]
    assert totals == sorted(totals)
    best = ranked[0]
    assert best["total_min"] <= best["total_expected"] <= best["total_max"]
    assert best["explanation"] and best["rule_versions"]
    assert best["accuracy_badge"] == {"verified": False, "pct_within_10": None, "n": 0}
    assert best["last_observed_at"] is not None
    assert q["rule_versions"] and q["explanation"][0].startswith("Cheapest:")
    assert queue.jobs == []  # mock prices are fresh

    quote = await priced.get(m.Quote, q["quote_id"])
    assert quote is not None and quote.pincode == PIN
    assert quote.context["local_time"] == "12:00" and quote.context["cache_hit"] is False
    rows = (
        await priced.execute(select(m.QuoteOption).where(m.QuoteOption.quote_id == quote.id))
    ).scalars()
    rows = list(rows)
    assert len(rows) == len(opts)
    top = next(r for r in rows if r.rank == 1)
    assert str(top.id) == best["option_id"] and top.rule_set_ids
    assert top.total_expected == best["total_expected"]

    g = await client.get(f"/v1/quotes/{q['quote_id']}", headers=h)
    assert g.status_code == 200
    assert [o["option_id"] for o in g.json()["options"]] == [o["option_id"] for o in opts]
    other = await _auth(client, "another-device-000000001")
    assert (await client.get(f"/v1/quotes/{q['quote_id']}", headers=other)).status_code == 404


async def test_compare_cached_for_identical_requests(
    client: AsyncClient, priced: AsyncSession
) -> None:
    h = await _auth(client)
    body = {"items": await _items(priced), "pincode": PIN, "local_time": "12:05"}
    a = (await client.post("/v1/compare", json=body, headers=h)).json()
    body["local_time"] = "12:10"  # same 15-minute bucket
    b = (await client.post("/v1/compare", json=body, headers=h)).json()
    assert a["quote_id"] != b["quote_id"]  # every request is its own quote
    qb = await priced.get(m.Quote, b["quote_id"])
    assert qb is not None and qb.context["cache_hit"] is True
    assert [o["total_expected"] for o in a["options"]] == [
        o["total_expected"] for o in b["options"]
    ]
    body["local_time"] = "23:30"
    c = (await client.post("/v1/compare", json=body, headers=h)).json()
    qc = await priced.get(m.Quote, c["quote_id"])
    assert qc is not None and qc.context["cache_hit"] is False


async def test_unknown_pincode(client: AsyncClient, priced: AsyncSession) -> None:
    h = await _auth(client)
    r = await client.post(
        "/v1/compare", json={"items": await _items(priced), "pincode": "799999"}, headers=h
    )
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_pincode"
    bad = await client.post("/v1/compare", json={"items": [], "pincode": "0123"}, headers=h)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"


async def test_empty_cart(client: AsyncClient) -> None:
    h = await _auth(client)
    r = await client.post("/v1/compare", json={"items": [], "pincode": PIN}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "empty_cart"
    cart = (await client.post("/v1/carts", json={"pincode": PIN}, headers=h)).json()
    r = await client.post("/v1/compare", json={"cart_id": cart["id"], "pincode": PIN}, headers=h)
    assert r.json()["error"]["code"] == "empty_cart"
    both = await client.post(
        "/v1/compare", json={"cart_id": cart["id"], "items": [], "pincode": PIN}, headers=h
    )
    assert both.status_code == 422


async def test_unknown_product(client: AsyncClient) -> None:
    h = await _auth(client)
    pid = "01900000-0000-7000-8000-000000000000"
    r = await client.post(
        "/v1/compare", json={"items": [{"product_id": pid, "qty": 1}], "pincode": PIN}, headers=h
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_product"


async def test_rate_limit(
    client: AsyncClient, priced: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "compare_rate_limit_per_min", 2)
    h = await _auth(client)
    body = {"items": await _items(priced), "pincode": PIN}
    codes = [(await client.post("/v1/compare", json=body, headers=h)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    r = await client.post("/v1/compare", json=body, headers=h)
    assert r.json()["error"]["code"] == "rate_limited"
    other = await _auth(client, "another-device-000000002")
    assert (await client.post("/v1/compare", json=body, headers=other)).status_code == 200


async def test_unserviceable_platform_left_out(client: AsyncClient, priced: AsyncSession) -> None:
    priced.add(
        m.PlatformCoverage(
            platform_id=PlatformId.BLINKIT,
            pincode=PIN,
            status=CoverageStatus.UNSERVICEABLE,
            observed_at=datetime.now(UTC),
            source="test",
        )
    )
    await priced.flush()
    h = await _auth(client)
    q = (
        await client.post(
            "/v1/compare", json={"items": await _items(priced), "pincode": PIN}, headers=h
        )
    ).json()
    assert not any("blinkit" in o["platforms"] for o in q["options"])
    quote = await priced.get(m.Quote, q["quote_id"])
    assert quote is not None and "blinkit" not in quote.context["platforms"]


async def test_dmart_below_min_order_kept_with_reason(
    client: AsyncClient, priced: AsyncSession
) -> None:
    h = await _auth(client)
    item = {"product_id": await _pid(priced, "Amul", "Butter", 100), "qty": 1}
    q = (
        await client.post(
            "/v1/compare",
            json={"items": [item], "pincode": PIN, "include_split": False},
            headers=h,
        )
    ).json()
    dmart = next(o for o in q["options"] if o["platforms"] == ["dmart_ready"])
    assert dmart["rank"] is None and dmart["excluded_reason"] == "below_min_order"
    row = await priced.get(m.QuoteOption, dmart["option_id"])
    assert row is not None and row.rank is None and row.excluded_reason == "below_min_order"


async def test_substitute_when_price_missing(client: AsyncClient, priced: AsyncSession) -> None:
    amul = await _pid(priced, "Amul", "Taaza Toned Milk", 500)
    listing_ids = (
        await priced.execute(
            select(m.PlatformListing.id).where(
                m.PlatformListing.product_id == amul,
                m.PlatformListing.platform_id == PlatformId.ZEPTO,
            )
        )
    ).scalars()
    await priced.execute(
        delete(m.PriceObservation).where(m.PriceObservation.listing_id.in_(list(listing_ids)))
    )
    h = await _auth(client)
    q = (
        await client.post(
            "/v1/compare",
            json={"items": [{"product_id": amul, "qty": 2}], "pincode": PIN},
            headers=h,
        )
    ).json()
    zepto = next(o for o in q["options"] if o["platforms"] == ["zepto"])
    assert zepto["missing"] == []
    (sub,) = zepto["substituted"]
    assert sub["product_id"] == amul and sub["platform_id"] == "zepto"
    assert sub["substitute_title"].endswith("500 ml") and sub["substitute_product_id"] != amul
    assert any("not identical" in line for line in zepto["explanation"])


async def test_stale_golden_prices_enqueue_one_refresh(
    bare_client: AsyncClient, catalog: AsyncSession, queue: FakeQueue
) -> None:
    h = await _auth(bare_client)
    body = {"items": await _items(catalog), "pincode": PIN, "local_time": "09:00"}
    r = await bare_client.post("/v1/compare", json=body, headers=h)
    assert r.status_code == 200
    q = r.json()
    assert all(o["rank"] is None for o in q["options"])
    assert {o["excluded_reason"] for o in q["options"]} == {"not_available"}
    body["local_time"] = "20:00"  # new cache bucket, refresh deduplicated
    assert (await bare_client.post("/v1/compare", json=body, headers=h)).status_code == 200
    assert queue.jobs == [("refresh_golden_prices", (CLUSTER,))]


async def test_accuracy_badge_from_stats(client: AsyncClient, priced: AsyncSession) -> None:
    now = datetime.now(UTC)
    for p, n, pct in (("zepto", 120, 0.91), ("blinkit", 12, 0.95)):
        priced.add(
            m.AccuracyStat(
                platform_id=PlatformId(p),
                pincode_cluster=CLUSTER,
                time_band="day",
                window_days=30,
                n=n,
                pct_within_1000=pct,
                mae_paise=500,
                bias_paise=0,
                computed_at=now,
            )
        )
    await priced.flush()
    h = await _auth(client)
    q = (
        await client.post(
            "/v1/compare",
            json={"items": await _items(priced), "pincode": PIN, "local_time": "13:00"},
            headers=h,
        )
    ).json()
    by = {tuple(o["platforms"]): o["accuracy_badge"] for o in q["options"]}
    assert by[("zepto",)] == {"verified": True, "pct_within_10": 91.0, "n": 120}
    assert by[("blinkit",)] == {"verified": False, "pct_within_10": 95.0, "n": 12}
    assert by[("instamart",)]["n"] == 0


# --- carts and memberships -----------------------------------------------------------------


async def test_cart_crud_and_compare_by_cart(client: AsyncClient, priced: AsyncSession) -> None:
    h = await _auth(client)
    items = await _items(priced)
    r = await client.post(
        "/v1/carts",
        json={"pincode": PIN, "name": "Weekly", "items": items + [items[0]]},
        headers=h,
    )
    assert r.status_code == 201, r.text
    cart = r.json()
    qty = {i["product_id"]: i["qty"] for i in cart["items"]}
    assert qty[items[0]["product_id"]] == 4  # duplicates merged
    assert any(i["title"] == "Amul Taaza Toned Milk 500 ml" for i in cart["items"])

    r = await client.patch(
        f"/v1/carts/{cart['id']}", json={"is_regular": True, "items": items[:1]}, headers=h
    )
    assert r.status_code == 200
    assert r.json()["is_regular"] is True and len(r.json()["items"]) == 1
    assert r.json()["name"] == "Weekly"
    listed = (await client.get("/v1/carts", headers=h)).json()
    assert [c["id"] for c in listed] == [cart["id"]]

    q = await client.post("/v1/compare", json={"cart_id": cart["id"], "pincode": PIN}, headers=h)
    assert q.status_code == 200
    quote = await priced.get(m.Quote, q.json()["quote_id"])
    assert quote is not None and str(quote.cart_id) == cart["id"]

    other = await _auth(client, "another-device-000000003")
    assert (
        await client.patch(f"/v1/carts/{cart['id']}", json={}, headers=other)
    ).status_code == 404
    bad = await client.post(
        "/v1/carts",
        json={
            "pincode": PIN,
            "items": [{"product_id": "01900000-0000-7000-8000-00000000000a", "qty": 1}],
        },
        headers=h,
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unknown_product"
    assert (
        await client.post("/v1/carts", json={"pincode": "799999"}, headers=h)
    ).status_code == 404
    assert (await client.delete(f"/v1/carts/{cart['id']}", headers=h)).status_code == 204
    assert (await client.get("/v1/carts", headers=h)).json() == []


async def test_memberships_replace_and_change_quotes(
    client: AsyncClient, priced: AsyncSession
) -> None:
    h = await _auth(client)
    r = await client.put(
        "/v1/me/memberships",
        json={"memberships": [{"membership": "zepto_club"}, {"membership": "amazon_prime"}]},
        headers=h,
    )
    assert r.status_code == 200
    assert {(x["membership"], x["platform_id"]) for x in r.json()["memberships"]} == {
        ("zepto_club", "zepto"),
        ("amazon_prime", "amazon_now"),
    }
    assert (await client.get("/v1/me/memberships", headers=h)).json() == r.json()
    other = await client.put(
        "/v1/me/memberships", json={"memberships": [{"membership": "other"}]}, headers=h
    )
    assert other.status_code == 422
    dup = await client.put(
        "/v1/me/memberships",
        json={"memberships": [{"membership": "zepto_club"}, {"membership": "zepto_club"}]},
        headers=h,
    )
    assert dup.json()["error"]["code"] == "duplicate_membership"

    q = (
        await client.post(
            "/v1/compare", json={"items": await _items(priced), "pincode": PIN}, headers=h
        )
    ).json()
    quote = await priced.get(m.Quote, q["quote_id"])
    assert quote is not None and quote.context["memberships"] == ["amazon_prime", "zepto_club"]
    cleared = await client.put("/v1/me/memberships", json={"memberships": []}, headers=h)
    assert cleared.json() == {"memberships": []}


# --- auth ------------------------------------------------------------------------------------


async def test_auth_refresh_and_errors(client: AsyncClient) -> None:
    r = await client.post("/v1/auth/device", json={"device_id": "auth-test-device-000001"})
    tok = r.json()
    assert tok["auth_provider"] == "anonymous" and tok["expires_in"] == 900
    me = {"Authorization": f"Bearer {tok['access_token']}"}
    assert (await client.get("/v1/carts", headers=me)).status_code == 200

    ref = await client.post("/v1/auth/refresh", json={"refresh_token": tok["refresh_token"]})
    assert ref.status_code == 200 and ref.json()["user_id"] == tok["user_id"]
    wrong = await client.post("/v1/auth/refresh", json={"refresh_token": tok["access_token"]})
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "invalid_token"
    bad = {"Authorization": f"Bearer {tok['refresh_token']}"}
    assert (await client.get("/v1/carts", headers=bad)).status_code == 401
    assert (await client.get("/v1/carts", headers={"Authorization": "Basic x"})).status_code == 401
    assert (await client.get("/v1/carts")).status_code == 401
    expired = issue_tokens(tok["user_id"], now=datetime.now(UTC) - timedelta(hours=1))
    r = await client.get("/v1/carts", headers={"Authorization": f"Bearer {expired.access_token}"})
    assert r.json()["error"]["code"] == "token_expired"
    # Legacy device header maps to the same user.
    legacy = {"X-Device-Id": "auth-test-device-000001"}
    assert (await client.get("/v1/carts", headers=legacy)).status_code == 200


async def test_google_upgrade_keeps_device_data(client: AsyncClient, priced: AsyncSession) -> None:
    device = "upgrade-test-device-0001"
    h = await _auth(client, device)
    await client.post("/v1/carts", json={"pincode": PIN, "name": "Mine"}, headers=h)
    anon_id = (await client.post("/v1/auth/device", json={"device_id": device})).json()["user_id"]

    r = await client.post(
        "/v1/auth/google", json={"id_token": "good-google-token-sub-0001", "device_id": device}
    )
    assert r.status_code == 200 and r.json()["auth_provider"] == "google"
    assert r.json()["user_id"] == anon_id  # same user, now a Google account
    g = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert [c["name"] for c in (await client.get("/v1/carts", headers=g)).json()] == ["Mine"]

    # A second device signs in to the same Google account: its data moves over.
    h2 = await _auth(client, "upgrade-test-device-0002")
    await client.post("/v1/carts", json={"pincode": PIN, "name": "Phone 2"}, headers=h2)
    await client.put(
        "/v1/me/memberships", json={"memberships": [{"membership": "swiggy_one"}]}, headers=h2
    )
    r2 = await client.post(
        "/v1/auth/google",
        json={"id_token": "good-google-token-sub-0001", "device_id": "upgrade-test-device-0002"},
    )
    assert r2.json()["user_id"] == anon_id
    names = sorted(c["name"] for c in (await client.get("/v1/carts", headers=g)).json())
    assert names == ["Mine", "Phone 2"]
    mems = (await client.get("/v1/me/memberships", headers=g)).json()["memberships"]
    assert [x["membership"] for x in mems] == ["swiggy_one"]

    fresh = await client.post("/v1/auth/google", json={"id_token": "good-google-token-sub-0002"})
    assert fresh.status_code == 200 and fresh.json()["user_id"] != anon_id
    bad = await client.post("/v1/auth/google", json={"id_token": "bad-token-xxxxxxxxxxxxxxx"})
    assert bad.status_code == 401
    n = await priced.scalar(
        select(func.count()).select_from(m.User).where(m.User.auth_provider == "google")
    )
    assert n == 2


async def test_google_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.tokens import JwksGoogleVerifier

    monkeypatch.setattr(get_settings(), "google_client_ids", [])
    with pytest.raises(ApiError) as e:
        JwksGoogleVerifier().verify("x" * 30)
    assert e.value.code == "google_sign_in_disabled"


# --- option lines and click-out (Prompt 12) ------------------------------------------------


async def test_options_carry_lines_and_fee_lines_sum_to_totals(
    client: AsyncClient, priced: AsyncSession
) -> None:
    h = await _auth(client)
    q = (
        await client.post(
            "/v1/compare",
            json={"items": await _items(priced), "pincode": PIN, "local_time": "23:30"},
            headers=h,
        )
    ).json()
    for o in q["options"]:
        if o["excluded_reason"]:
            continue
        assert sum(x["line_total_paise"] for x in o["lines"]) == o["subtotal_paise"]
        for key, field in (
            ("min", "total_min"),
            ("expected", "total_expected"),
            ("max", "total_max"),
        ):
            fees = sum(f[key] for f in o["fee_lines"])
            assert o["subtotal_paise"] + fees + o["missing_penalty_paise"] == o[field], o
    single = next(o for o in q["options"] if o["kind"] == "single" and o["rank"])
    assert {x["qty"] for x in single["lines"]} == {1, 2}
    assert all(x["platform_id"] == single["platforms"][0] for x in single["lines"])


async def test_affiliate_click(client: AsyncClient, priced: AsyncSession) -> None:
    h = await _auth(client)
    q = (
        await client.post(
            "/v1/compare", json={"items": await _items(priced), "pincode": PIN}, headers=h
        )
    ).json()
    best = next(o for o in q["options"] if o["rank"] == 1)
    platform = best["platforms"][0]
    r = await client.post(
        "/v1/affiliate/click",
        json={"quote_option_id": best["option_id"], "platform_id": platform},
        headers=h,
    )
    assert r.status_code == 200, r.text
    out = r.json()
    web = await priced.scalar(select(m.Platform.web_url).where(m.Platform.id == platform))
    assert out["url"] == web and len(out["click_ref"]) >= 20
    row = await priced.scalar(
        select(m.AffiliateClick).where(m.AffiliateClick.click_ref == out["click_ref"])
    )
    assert row is not None and str(row.quote_option_id) == best["option_id"]
    assert row.network is None

    other_platform = "dmart_ready" if platform != "dmart_ready" else "zepto"
    bad = await client.post(
        "/v1/affiliate/click",
        json={"quote_option_id": best["option_id"], "platform_id": other_platform},
        headers=h,
    )
    assert bad.status_code == 422
    stranger = await _auth(client, "another-device-000000009")
    r = await client.post(
        "/v1/affiliate/click",
        json={"quote_option_id": best["option_id"], "platform_id": platform},
        headers=stranger,
    )
    assert r.status_code == 404


def test_plain_link_rejects_non_https_templates() -> None:
    from app.affiliate.links import plain_link

    p = m.Platform(id=PlatformId.ZEPTO, name="Zepto", web_url="https://www.zepto.com", active=True)
    p.deep_link_template = "{web_url}/?ref={click_ref}"
    assert plain_link(p, "abc") == "https://www.zepto.com/?ref=abc"
    p.deep_link_template = "javascript:alert(1)"
    assert plain_link(p, "abc") == "https://www.zepto.com"
