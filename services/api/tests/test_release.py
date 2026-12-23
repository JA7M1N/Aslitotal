"""Prompt 20: feature flags, city waitlist, ops metrics and alert watchdog."""

import time
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import ops
from app.db import models as m
from app.flags import all_flags, is_enabled
from app.redis_client import get_redis
from tests.support import PIN, admin_headers
from tests.test_compare import _auth, _items

ADMIN = admin_headers("admin", "admin@test.local")
EDITOR = admin_headers("editor")
# A minute far in the future so these keys never collide with real traffic in the shared Redis.
FUTURE = time.time() + 400 * 86400


async def _clear_ops() -> None:
    r = get_redis()
    keys = [k async for k in r.scan_iter("ops:*")]
    if keys:
        await r.delete(*keys)


@pytest.fixture(autouse=True)
async def clean_ops() -> Any:
    await _clear_ops()
    yield
    await _clear_ops()


# --- flags ---------------------------------------------------------------------------------------


async def test_flag_precedence(db: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    assert await is_enabled(db, "split_optimiser") is True
    assert await is_enabled(db, "llm_fallback") is False
    monkeypatch.setenv("FLAG_LLM_FALLBACK", "1")
    assert await is_enabled(db, "llm_fallback") is True
    db.add(m.FeatureFlag(key="llm_fallback", enabled=False, updated_by="t"))
    await db.flush()
    assert await is_enabled(db, "llm_fallback") is False
    assert (await all_flags(db))["llm_fallback"] is False
    with pytest.raises(KeyError):
        await is_enabled(db, "nope")


async def test_admin_flags_and_split_flag(client: AsyncClient, priced: AsyncSession) -> None:
    r = await client.get("/v1/admin/flags", headers=EDITOR)
    assert {f["key"] for f in r.json()["flags"]} == {
        "split_optimiser",
        "llm_fallback",
        "licensed_adapter",
        "b2b_api",
    }
    assert (
        await client.put("/v1/admin/flags/split_optimiser", json={"enabled": False}, headers=EDITOR)
    ).status_code == 403
    r = await client.put("/v1/admin/flags/split_optimiser", json={"enabled": False}, headers=ADMIN)
    assert r.status_code == 200
    assert (
        await client.put("/v1/admin/flags/bogus", json={"enabled": True}, headers=ADMIN)
    ).status_code == 404
    audit = await priced.scalar(select(m.AuditLog).where(m.AuditLog.entity_id == "split_optimiser"))
    assert audit is not None and audit.diff == {"before": True, "after": False}

    h = await _auth(client)
    body = {"items": await _items(priced), "pincode": PIN, "local_time": "12:00"}
    r = await client.post("/v1/compare", json=body, headers=h)
    assert r.status_code == 200, r.text
    assert all(o["kind"] == "single" for o in r.json()["options"])
    quote = await priced.get(m.Quote, r.json()["quote_id"])
    assert quote is not None and quote.context["include_split"] is False


async def test_b2b_flag_switches_api_off(client: AsyncClient) -> None:
    await client.put("/v1/admin/flags/b2b_api", json={"enabled": False}, headers=ADMIN)
    r = await client.get("/b2b/v1/me", headers={"X-API-Key": "asli_b2b_whatever"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "b2b_disabled"


# --- launch gating -------------------------------------------------------------------------------


async def test_launch_and_waitlist(client: AsyncClient, priced: AsyncSession) -> None:
    assert (await client.get("/v1/launch")).json() == {"cities": ["Bengaluru"]}
    h = await _auth(client)
    r = await client.post("/v1/waitlist", json={"pincode": PIN}, headers=h)
    assert r.status_code == 409  # 560034 is Bengaluru, already live
    other = await priced.scalar(
        select(m.Pincode.pincode).where(m.Pincode.city != "Bengaluru").limit(1)
    )
    pin = other or "110001"
    for _ in range(2):
        r = await client.post("/v1/waitlist", json={"pincode": pin}, headers=h)
        assert r.status_code == 201 and r.json()["joined"]
    n = len(
        (await priced.scalars(select(m.WaitlistEntry).where(m.WaitlistEntry.pincode == pin))).all()
    )
    assert n == 1
    assert (await client.post("/v1/waitlist", json={"pincode": "12"}, headers=h)).status_code == 422


# --- ops metrics and alerts ----------------------------------------------------------------------


async def test_middleware_records_requests(client: AsyncClient) -> None:
    await client.get("/v1/launch")
    await client.get("/v1/does-not-exist")
    r = get_redis()
    h = await r.hgetall(f"ops:req:{int(time.time() // 60)}")
    assert int(h.get("total", 0)) >= 2


async def test_evaluate_thresholds_and_watchdog(catalog: AsyncSession) -> None:
    db = catalog
    r = get_redis()
    now = FUTURE
    prev = int(now // 60) - 1
    for i in range(100):
        await ops.record_request(
            r, 500 if i < 3 else 200, "/v1/compare", 2000 if i < 10 else 300, now=prev * 60 + 1
        )
    st = await ops.evaluate(db, r, now)
    by = {c.rule: c for c in st.checks}
    assert by["api_5xx_rate"].firing and by["api_5xx_rate"].value == 0.03
    assert by["compare_p95_ms"].firing and by["compare_p95_ms"].value == 2000.0
    assert by["retention_job"].firing and by["retention_job"].note == "never ran"
    assert not by["queue_depth"].firing and not by["adapter_circuit_open"].firing

    await ops.heartbeat(r, "run_retention", True)
    await ops.mark_adapter_blocked(r, "licensed_provider", "circuit_open")
    db.add(
        m.FeeDriftAlert(
            platform_id="zepto",
            city="Bengaluru",
            fee_type="handling",
            sample_count=5,
            outside_count=4,
        )
    )
    await db.flush()
    st = await ops.evaluate(db, r, time.time())
    by = {c.rule: c for c in st.checks}
    assert not by["retention_job"].firing
    assert by["adapter_circuit_open"].firing and by["adapter_circuit_open"].value == [
        "licensed_provider"
    ]
    assert by["fee_drift_alerts"].firing

    posted: list[dict[str, Any]] = []

    async def poster(url: str, payload: dict[str, Any]) -> None:
        posted.append(payload)

    out = await ops.watchdog(db, r, "https://hooks.test/x", poster=poster)
    assert set(out["sent"]) == {"adapter_circuit_open", "fee_drift_alerts"}
    assert all(p["text"].startswith("[AsliTotal]") for p in posted)
    again = await ops.watchdog(db, r, "https://hooks.test/x", poster=poster)
    assert again["sent"] == []  # cooldown: no repeat within 30 min


def test_p95() -> None:
    assert ops.p95([]) == 0.0
    assert ops.p95([float(x) for x in range(1, 101)]) == 95.0
    assert ops.p95([300.0] * 90 + [2000.0] * 10) == 2000.0
