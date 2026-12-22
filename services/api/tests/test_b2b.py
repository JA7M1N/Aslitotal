"""Prompt 18: B2B eligibility, suppression, API keys, limits, metering, no user data."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.b2b import plans
from app.b2b.aggregate import (
    IST,
    MIN_CONTRIBUTORS,
    build_b2b_daily,
    build_fee_index_monthly,
    set_mock_visibility,
)
from app.b2b.export import build_export
from app.db import models as m
from asli_core.domain import PlatformId
from tests.support import PIN, FakeQueue, admin_headers

ADMIN = admin_headers("admin", "admin@test.local")
EDITOR = admin_headers("editor")


def _today() -> Any:
    return datetime.now(UTC).astimezone(IST).date()


async def _listing(db: AsyncSession) -> m.PlatformListing:
    row = await db.scalar(
        select(m.PlatformListing)
        .where(
            m.PlatformListing.product_id.is_not(None),
            m.PlatformListing.platform_id == PlatformId.ZEPTO,
            m.PlatformListing.match_status.in_(["auto", "confirmed"]),
        )
        .limit(1)
    )
    assert row is not None
    return row


async def _user(db: AsyncSession, i: int, consent: bool | None) -> str:
    u = m.User(auth_provider="anonymous", auth_sub=f"b2b-test-{i}")
    db.add(u)
    await db.flush()
    if consent is not None:
        db.add(m.Consent(user_id=u.id, purpose="b2b_aggregate", version="v1", granted=consent))
    await db.flush()
    return str(u.id)


async def _contribute(
    db: AsyncSession, listing: m.PlatformListing, user_id: str, price: int, at: datetime
) -> None:
    db.add(
        m.PriceObservation(
            listing_id=listing.id,
            pincode=PIN,
            price_paise=price,
            mrp_paise=price + 1000,
            in_stock=True,
            observed_at=at,
            source="contributed",
            confidence=0.9,
            contributor_user_id=user_id,
        )
    )
    await db.flush()


async def _eligible_count(db: AsyncSession, listing_id: str, source: str) -> int:
    n = await db.scalar(
        text(
            "SELECT count(*) FROM b2b_eligible_observations o JOIN price_observations p "
            "ON p.id = o.id WHERE p.listing_id = :l AND o.source::text = :s"
        ),
        {"l": listing_id, "s": source},
    )
    return int(n or 0)


# --- eligibility -----------------------------------------------------------------------------


async def test_eligibility_view_respects_consent_and_mock_switch(priced: AsyncSession) -> None:
    db = priced
    lst = await _listing(db)
    now = datetime.now(UTC)
    granted = await _user(db, 1, True)
    never = await _user(db, 2, None)
    revoked = await _user(db, 3, True)
    db.add(
        m.Consent(
            user_id=revoked,
            purpose="b2b_aggregate",
            version="v1",
            granted=False,
            ts=datetime.now(UTC) + timedelta(seconds=5),
        )
    )
    await db.flush()
    for u in (granted, never, revoked):
        await _contribute(db, lst, u, 5000, now)
    contributors = await db.scalars(
        text(
            "SELECT DISTINCT p.contributor_user_id FROM b2b_eligible_observations o "
            "JOIN price_observations p ON p.id = o.id WHERE p.listing_id = :l "
            "AND p.contributor_user_id IS NOT NULL"
        ),
        {"l": lst.id},
    )
    assert {str(c) for c in contributors} == {granted}

    await set_mock_visibility(db, False)
    assert await _eligible_count(db, lst.id, "mock") == 0
    await set_mock_visibility(db, True)
    assert await _eligible_count(db, lst.id, "mock") > 0


# --- aggregation and suppression ------------------------------------------------------------


async def test_daily_cells_suppress_small_contributor_groups(priced: AsyncSession) -> None:
    db = priced
    lst = await _listing(db)
    noon = datetime.combine(_today(), datetime.min.time(), IST).replace(hour=12)
    users = [await _user(db, 10 + i, True) for i in range(MIN_CONTRIBUTORS)]
    for i, u in enumerate(users[:-1]):
        await _contribute(db, lst, u, 5000 + i * 100, noon)

    rep = await build_b2b_daily(db, _today(), include_mock=False)
    assert rep.cells >= 1 and rep.suppressed >= 1
    cell = await db.scalar(
        select(m.B2BDaily).where(
            m.B2BDaily.product_id == lst.product_id, m.B2BDaily.platform_id == lst.platform_id
        )
    )
    assert cell is not None and cell.suppressed and not cell.licensed_only
    assert cell.median_price_paise is None and cell.distinct_contributors == MIN_CONTRIBUTORS - 1

    await _contribute(db, lst, users[-1], 5400, noon)
    await build_b2b_daily(db, _today(), include_mock=False)
    await db.refresh(cell)
    assert not cell.suppressed and cell.distinct_contributors == MIN_CONTRIBUTORS
    assert cell.median_price_paise == 5200 and cell.min_price_paise == 5000
    assert cell.median_mrp_paise == 6200 and cell.discount_vs_mrp_pct is not None
    assert cell.in_stock_rate == 1.0 and cell.low_30d_paise == 5000


async def test_provider_data_cells_are_not_suppressed(priced: AsyncSession) -> None:
    rep = await build_b2b_daily(priced, _today(), include_mock=True)
    assert rep.cells > 0
    cells = list(await priced.scalars(select(m.B2BDaily).where(m.B2BDaily.licensed_only)))
    assert cells and all(not c.suppressed and c.median_price_paise for c in cells)
    assert any(c.fee_load_500_paise for c in cells)


async def test_fee_index_needs_five_orders(priced: AsyncSession) -> None:
    db = priced
    when = datetime(2026, 11, 15, 8, 0, tzinfo=UTC)
    for i in range(6):
        v = m.Verification(platform_id=PlatformId.BLINKIT, status="parsed", pincode=PIN)
        db.add(v)
        await db.flush()
        for fee_type, amt in (("delivery", 3000 if i % 2 else 0), ("handling", 1100)):
            db.add(
                m.FeeObservation(
                    platform_id=PlatformId.BLINKIT,
                    pincode=PIN,
                    fee_type=fee_type,
                    amount_paise=amt,
                    cart_subtotal_paise=45000,
                    verification_id=v.id,
                    observed_at=when,
                )
            )
    for _ in range(4):
        v = m.Verification(platform_id=PlatformId.ZEPTO, status="parsed", pincode=PIN)
        db.add(v)
        await db.flush()
        db.add(
            m.FeeObservation(
                platform_id=PlatformId.ZEPTO,
                pincode=PIN,
                fee_type="handling",
                amount_paise=900,
                verification_id=v.id,
                observed_at=when,
            )
        )
    await db.flush()
    rep = await build_fee_index_monthly(db, "2026-11")
    assert (rep.rows, rep.suppressed) == (1, 1)
    row = await db.scalar(select(m.FeeIndexMonthly).where(m.FeeIndexMonthly.month == "2026-11"))
    assert row is not None and row.platform_id == PlatformId.BLINKIT and row.orders == 6
    assert row.avg_fees_paise == 2600
    assert row.fee_type_share == {"delivery": 0.5, "handling": 1.0}
    assert row.avg_fee_by_type_paise == {"delivery": 1500, "handling": 1100}


# --- API ---------------------------------------------------------------------------------------


async def _org_key(client: AsyncClient, plan: str = "pilot", rpm: int = 60) -> dict[str, str]:
    r = await client.post(
        "/v1/admin/b2b/orgs", json={"name": "Test Brand", "plan": plan}, headers=ADMIN
    )
    assert r.status_code == 201, r.text
    org = r.json()["id"]
    r = await client.post(
        f"/v1/admin/b2b/orgs/{org}/keys", json={"rate_limit_per_min": rpm}, headers=ADMIN
    )
    assert r.status_code == 201, r.text
    assert r.json()["api_key"].startswith("asli_b2b_")
    return {"X-API-Key": r.json()["api_key"], "org": org, "key_id": r.json()["id"]}


def _h(k: dict[str, str]) -> dict[str, str]:
    return {"X-API-Key": k["X-API-Key"]}


async def test_admin_org_endpoints_need_admin(client: AsyncClient) -> None:
    r = await client.post("/v1/admin/b2b/orgs", json={"name": "X Co"}, headers=EDITOR)
    assert r.status_code == 403
    k = await _org_key(client)
    r = await client.get("/v1/admin/b2b/orgs", headers=EDITOR)
    org = next(o for o in r.json()["orgs"] if o["id"] == k["org"])
    assert org["keys"][0]["prefix"] and "key_hash" not in json.dumps(org)


async def test_api_key_auth_and_revocation(client: AsyncClient) -> None:
    assert (await client.get("/b2b/v1/me")).json()["error"]["code"] == "missing_api_key"
    r = await client.get("/b2b/v1/me", headers={"X-API-Key": "asli_b2b_nope"})
    assert r.status_code == 401
    k = await _org_key(client)
    r = await client.get("/b2b/v1/me", headers=_h(k))
    assert r.status_code == 200 and r.json()["plan"] == "pilot"
    assert r.json()["limits"]["history_days"] == plans.PLANS["pilot"].history_days
    await client.post(f"/v1/admin/b2b/keys/{k['key_id']}/revoke", headers=ADMIN)
    assert (await client.get("/b2b/v1/me", headers=_h(k))).status_code == 401


async def test_rate_limit_and_daily_plan_limit(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    k = await _org_key(client, rpm=2)
    codes = [(await client.get("/b2b/v1/me", headers=_h(k))).status_code for _ in range(3)]
    assert codes == [200, 200, 429]

    k2 = await _org_key(client)
    tiny = plans.PlanLimits(1, 1, 1, 30, 1, 2)
    monkeypatch.setitem(plans.PLANS, "pilot", tiny)
    codes = [(await client.get("/b2b/v1/me", headers=_h(k2))).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


async def test_prices_watchlists_exports_and_metering(
    client: AsyncClient, priced: AsyncSession, queue: FakeQueue
) -> None:
    db = priced
    await build_b2b_daily(db, _today(), include_mock=True)
    k = await _org_key(client)
    pids = [str(p) for p in await db.scalars(select(m.B2BDaily.product_id).distinct().limit(3))]
    r = await client.get(
        "/b2b/v1/prices", params={"product_ids": ",".join(pids), "pincodes": PIN}, headers=_h(k)
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["cells"] and body["pincode_clusters"][PIN]
    assert "user" not in json.dumps(body) and "contributor" not in json.dumps(body)

    r = await client.get(
        "/b2b/v1/prices",
        params={"product_ids": pids[0], "from": (_today() - timedelta(days=400)).isoformat()},
        headers=_h(k),
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "plan_limit"

    r = await client.get("/b2b/v1/availability", params={"product_ids": pids[0]}, headers=_h(k))
    assert r.status_code == 200 and all("stockout" in c for c in r.json()["cells"])

    wl = {"name": "Dairy", "product_ids": pids, "pincodes": [PIN]}
    r = await client.post("/b2b/v1/watchlists", json=wl, headers=_h(k))
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    assert (await client.post("/b2b/v1/watchlists", json=wl, headers=_h(k))).status_code == 201
    r = await client.post("/b2b/v1/watchlists", json=wl, headers=_h(k))
    assert r.status_code == 403  # pilot: 2 watchlists
    bad = {**wl, "pincodes": ["999999"]}
    assert (await client.post("/b2b/v1/watchlists", json=bad, headers=_h(k))).status_code in (
        403,
        422,
    )

    r = await client.get("/b2b/v1/prices", params={"watchlist_id": wid}, headers=_h(k))
    assert r.status_code == 200 and r.json()["cells"]

    r = await client.post("/b2b/v1/exports", json={"watchlist_id": wid}, headers=_h(k))
    assert r.status_code == 202, r.text
    eid = r.json()["export_id"]
    assert ("build_b2b_export", (eid,)) in queue.jobs

    class Store:
        saved: dict[str, bytes] = {}

        def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
            self.saved[key] = data

        def presign_get(self, key: str, expires_in: int) -> str:
            return f"https://signed.example/{key}"

        def presign_put(self, key: str, content_type: str, expires_in: int) -> str:
            return ""

        def delete(self, key: str) -> None:
            pass

    store = Store()
    exp = await build_export(db, eid, store)  # type: ignore[arg-type]
    assert exp.status == "done" and exp.row_count
    csv_text = next(iter(store.saved.values())).decode()
    assert csv_text.startswith("day,product_id,platform_id,cluster_id")
    assert "user" not in csv_text

    other = await _org_key(client)
    r = await client.get(f"/b2b/v1/exports/{eid}", headers=_h(other))
    assert r.status_code == 404
    r = await client.get("/b2b/v1/watchlists", headers=_h(other))
    assert r.json()["watchlists"] == []

    used = await db.scalar(
        select(func.count()).select_from(m.B2BUsage).where(m.B2BUsage.org_id == k["org"])
    )
    assert used == 6  # successful calls only


async def test_public_fee_index(client: AsyncClient, priced: AsyncSession) -> None:
    priced.add(
        m.FeeIndexMonthly(
            platform_id=PlatformId.ZEPTO,
            city="Bengaluru",
            month="2026-11",
            orders=12,
            avg_fees_paise=2300,
            fee_type_share={"handling": 1.0},
            avg_fee_by_type_paise={"handling": 2300},
        )
    )
    await priced.flush()
    r = await client.get("/v1/public/fee-index/bengaluru")
    assert r.status_code == 200
    body = r.json()
    assert body["latest_month"] == "2026-11" and body["rows"][0]["platform_id"] == "zepto"
    assert "Not affiliated" in body["methodology"]


async def test_licensed_rows_need_b2b_flag(priced: AsyncSession) -> None:
    db = priced
    lst = await _listing(db)
    db.add(
        m.DataSourceFlags(
            adapter_id="licensed_no_b2b",
            tos_reviewed=True,
            legal_opinion_ref="LO-1",
            max_rps=1,
            allowed_uses=["consumer"],
            enabled=True,
            updated_by="test",
        )
    )
    await db.flush()
    db.add(
        m.PriceObservation(
            listing_id=lst.id,
            pincode=PIN,
            price_paise=4321,
            in_stock=True,
            observed_at=datetime.now(UTC),
            source="licensed",
            confidence=1.0,
            adapter_id="licensed_no_b2b",
        )
    )
    await db.flush()
    assert await _eligible_count(db, lst.id, "licensed") == 0
    flags = await db.get(m.DataSourceFlags, "licensed_no_b2b")
    assert flags is not None
    flags.allowed_uses = ["consumer", "b2b"]
    await db.flush()
    assert await _eligible_count(db, lst.id, "licensed") == 1


async def test_b2b_openapi_contract(client: AsyncClient) -> None:
    doc = (await client.get("/b2b/v1/openapi.json")).json()
    assert doc["info"]["title"].startswith("AsliTotal B2B")
    assert "/b2b/v1/prices" in doc["paths"] and all(p.startswith("/b2b/v1/") for p in doc["paths"])


async def test_bad_ids_are_422(client: AsyncClient) -> None:
    k = await _org_key(client)
    r = await client.get("/b2b/v1/prices", params={"product_ids": "x,"}, headers=_h(k))
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_product_id"
    wl = {"product_ids": [""], "pincodes": ["560034"]}
    r = await client.post("/b2b/v1/watchlists", json=wl, headers=_h(k))
    assert r.status_code == 422
