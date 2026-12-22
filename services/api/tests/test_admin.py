"""Prompt 16: admin login (password + TOTP), roles, fee-rule draft/simulate/publish/rollback,
drift helper, parse review, data sources, KPIs."""

import time as _time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin import totp
from app.admin.passwords import hash_password, verify_password
from app.db import models as m
from app.fees.store import sync_configs_from_disk
from asli_core.domain import PlatformId, VerificationStatus
from tests.support import PIN, FakeQueue, admin_headers, make_client
from tests.test_compare import _auth, _pid

EDITOR = admin_headers("editor")
ADMIN = admin_headers("admin", "admin@test.local")


@pytest.fixture
async def aclient(priced: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    async for c in make_client(priced, queue):
        yield c


def test_password_hash_and_totp() -> None:
    h = hash_password("correct horse battery")
    assert verify_password("correct horse battery", h) and not verify_password("nope", h)
    assert not verify_password("x", "md5$abc")
    secret = totp.new_secret()
    now = _time.time()
    code = totp.code_at(secret, now)
    assert totp.verify(secret, code, at=now)
    assert totp.verify(secret, code, at=now + 30)  # one step of drift
    assert not totp.verify(secret, code, at=now + 120)
    assert not totp.verify(secret, "12ab56", at=now)
    # RFC 6238 test vector (SHA-1, T=59s): 94287082 -> last 6 digits
    rfc = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.code_at(rfc, 59) == "287082"
    assert totp.provisioning_uri(secret, "a@b.c").startswith("otpauth://totp/AsliTotal%20Admin:")


async def test_login_needs_password_and_totp(aclient: AsyncClient, priced: AsyncSession) -> None:
    secret = totp.new_secret()
    priced.add(
        m.AdminUser(
            email="Ops@Example.com",
            password_hash=hash_password("a long password!"),
            totp_secret=secret,
            role="editor",
            active=True,
        )
    )
    await priced.flush()
    code = totp.code_at(secret, _time.time())
    bad = await aclient.post(
        "/v1/admin/auth/login",
        json={"email": "ops@example.com", "password": "wrong", "totp": code},
    )
    assert bad.status_code == 401 and bad.json()["error"]["code"] == "invalid_credentials"
    wrong_code = "000000" if code != "000000" else "111111"
    bad2 = await aclient.post(
        "/v1/admin/auth/login",
        json={"email": "ops@example.com", "password": "a long password!", "totp": wrong_code},
    )
    assert bad2.status_code == 401
    ok = await aclient.post(
        "/v1/admin/auth/login",
        json={"email": "ops@example.com", "password": "a long password!", "totp": code},
    )
    assert ok.status_code == 200 and ok.json()["role"] == "editor"
    h = {"Authorization": f"Bearer {ok.json()['access_token']}"}
    me = (await aclient.get("/v1/admin/me", headers=h)).json()
    assert me["email"] == "Ops@Example.com" and me["role"] == "editor"


async def test_admin_routes_reject_user_tokens(aclient: AsyncClient) -> None:
    user = await _auth(aclient)
    assert (await aclient.get("/v1/admin/fee-rules", headers=user)).status_code == 401
    assert (await aclient.get("/v1/admin/fee-rules")).status_code == 401
    assert (await aclient.get("/v1/admin/audit-log", headers=EDITOR)).status_code == 403
    assert (await aclient.get("/v1/admin/audit-log", headers=ADMIN)).status_code == 200


async def _blinkit_active(c: AsyncClient) -> dict[str, Any]:
    rows = (await c.get("/v1/admin/fee-rules?platform=blinkit", headers=EDITOR)).json()
    active = next(r for r in rows if r["status"] == "active")
    return dict((await c.get(f"/v1/admin/fee-rules/{active['id']}", headers=EDITOR)).json())


async def test_editor_changes_small_cart_fee_end_to_end(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    await sync_configs_from_disk(priced)
    active = await _blinkit_active(aclient)
    cfg = active["config"]
    small = next(f for f in cfg["fees"] if f["id"] == "small_cart")
    old_amount = small["amount_paise"]
    cfg = {**cfg, "version": "2026-12-23.1"}
    next(f for f in cfg["fees"] if f["id"] == "small_cart")["amount_paise"] = old_amount + 1500

    invalid = await aclient.post(
        "/v1/admin/fee-rules/drafts",
        json={"config": {**cfg, "fees": [{"id": "x", "type": "nope"}]}},
        headers=EDITOR,
    )
    assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "invalid_fee_config"
    r = await aclient.post("/v1/admin/fee-rules/drafts", json={"config": cfg}, headers=EDITOR)
    assert r.status_code == 201, r.text
    draft_id = r.json()["id"]

    sim = await aclient.post(
        f"/v1/admin/fee-rules/{draft_id}/simulate",
        json={"subtotal_paise": 5000, "local_time": "13:00"},
        headers=EDITOR,
    )
    assert sim.status_code == 200
    body = sim.json()
    by = {s: {ln["fee_id"]: ln for ln in body[s]["lines"]} for s in ("candidate", "active")}
    assert by["candidate"]["small_cart"]["expected"] == old_amount + 1500
    assert by["active"]["small_cart"]["expected"] == old_amount
    assert body["active"]["version"] == active["version"]

    # A compare before publishing caches the old total...
    user = await _auth(aclient)
    items = [{"product_id": await _pid(priced, "Tata", "Salt", 1000), "qty": 1}]

    async def blinkit_versions() -> list[str]:
        q = (
            await aclient.post(
                "/v1/compare",
                json={"items": items, "pincode": PIN, "local_time": "13:00"},
                headers=user,
            )
        ).json()
        opt = next(o for o in q["options"] if o["platforms"] == ["blinkit"])
        return [v for v in opt["rule_versions"] if v.startswith("blinkit")]

    assert await blinkit_versions() == [f"blinkit@{active['version']}"]
    pub = await aclient.post(f"/v1/admin/fee-rules/{draft_id}/publish", headers=EDITOR)
    assert pub.status_code == 200 and pub.json()["status"] == "active"
    # ...and the next compare uses the new version straight away.
    assert await blinkit_versions() == ["blinkit@2026-12-23.1"]

    log = (await aclient.get("/v1/admin/audit-log?entity=fee_rule_set", headers=ADMIN)).json()
    actions = [(e["action"], e["actor"]) for e in log]
    assert ("fee_rules.publish", "admin:editor@test.local") in actions
    assert ("fee_rules.draft", "admin:editor@test.local") in actions

    rb = await aclient.post(f"/v1/admin/fee-rules/{draft_id}/rollback", headers=EDITOR)
    assert rb.status_code == 200, rb.text
    restored = rb.json()
    assert restored["version"] == "2026-12-23.2" or restored["version"].endswith(".1")
    assert restored["source_note"] == f"Rollback of 2026-12-23.1 to {active['version']}"
    restored_cfg = (
        await aclient.get(f"/v1/admin/fee-rules/{restored['id']}", headers=EDITOR)
    ).json()
    small_now = next(f for f in restored_cfg["config"]["fees"] if f["id"] == "small_cart")
    assert small_now["amount_paise"] == old_amount  # the old fee is back
    assert await blinkit_versions() == [f"blinkit@{restored['version']}"]
    again = await aclient.post(f"/v1/admin/fee-rules/{draft_id}/rollback", headers=EDITOR)
    assert again.status_code == 409  # the set we rolled back from is now retired
    log = (await aclient.get("/v1/admin/audit-log?entity=fee_rule_set", headers=ADMIN)).json()
    assert log[0]["action"] == "fee_rules.rollback"
    assert log[0]["diff"]["from_version"] == "2026-12-23.1"


async def test_drift_alert_detail_prefills_a_draft(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    await sync_configs_from_disk(priced)
    obs = []
    for amount in (4000, 4200, 4100):
        o = m.FeeObservation(
            platform_id=PlatformId.BLINKIT,
            pincode=PIN,
            fee_type="small_cart",
            amount_paise=amount,
            cart_subtotal_paise=6000,
            observed_local_time="13:00",
            observed_at=datetime.now(UTC) - timedelta(hours=2),
        )
        priced.add(o)
        obs.append(o)
    await priced.flush()
    alert = m.FeeDriftAlert(
        platform_id=PlatformId.BLINKIT,
        city="Bengaluru",
        fee_type="small_cart",
        sample_count=3,
        outside_count=3,
        example_ids=[str(o.id) for o in obs],
        rule_set_version="2026-11-15.1",
    )
    priced.add(alert)
    await priced.flush()
    d = (await aclient.get(f"/v1/admin/fee-drift-alerts/{alert.id}", headers=EDITOR)).json()
    assert d["suggested_amount_paise"] == 4100 and len(d["observations"]) == 3
    draft = d["suggested_draft"]
    assert next(f for f in draft["fees"] if f["id"] == "small_cart")["amount_paise"] == 4100
    assert draft["version"] != "2026-11-15.1"
    r = await aclient.post("/v1/admin/fee-rules/drafts", json={"config": draft}, headers=EDITOR)
    assert r.status_code == 201, r.text


async def test_parse_review_queue(
    aclient: AsyncClient, priced: AsyncSession, queue: FakeQueue
) -> None:
    v = m.Verification(
        status=VerificationStatus.PARSED,
        needs_review=True,
        pincode=PIN,
        raw_blocks=[{"text": "Bill details", "bbox": [0, 0, 1, 1]}],
        parse_confidence=0.3,
    )
    w = m.Verification(status=VerificationStatus.PARSED, needs_review=True, pincode=PIN)
    priced.add_all([v, w])
    await priced.flush()
    items = (await aclient.get("/v1/admin/verifications/review", headers=EDITOR)).json()
    assert {i["verification_id"] for i in items} == {str(v.id), str(w.id)}
    assert next(i for i in items if i["verification_id"] == str(v.id))["lines"] == ["Bill details"]
    r = await aclient.post(
        f"/v1/admin/verifications/{v.id}/decide",
        json={"action": "approve", "platform_id": "zepto"},
        headers=EDITOR,
    )
    assert r.json() == {"verification_id": str(v.id), "status": "pending"}
    assert ("parse_verification", (str(v.id),)) in queue.jobs
    r = await aclient.post(
        f"/v1/admin/verifications/{w.id}/decide", json={"action": "reject"}, headers=EDITOR
    )
    assert r.json()["status"] == "rejected"
    assert (await aclient.get("/v1/admin/verifications/review", headers=EDITOR)).json() == []


async def test_data_source_compliance_changes_need_admin_and_legal_ref(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    flags = (await aclient.get("/v1/admin/data-sources", headers=EDITOR)).json()
    assert "kill_switch" in flags
    adapter = flags["sources"][0]["adapter_id"]
    url = f"/v1/admin/data-sources/{adapter}"
    r = await aclient.patch(url, json={"enabled": False, "legal_opinion_ref": "x"}, headers=EDITOR)
    assert r.status_code == 403
    r = await aclient.patch(url, json={"enabled": False}, headers=ADMIN)
    assert r.status_code == 422 and r.json()["error"]["code"] == "legal_opinion_required"
    r = await aclient.patch(
        url, json={"enabled": False, "legal_opinion_ref": "LO-2026-12-01"}, headers=ADMIN
    )
    assert r.status_code == 200 and r.json()["enabled"] is False
    r = await aclient.patch(url, json={"max_rps": 2.0}, headers=EDITOR)  # not a compliance field
    assert r.status_code == 200 and r.json()["max_rps"] == 2.0
    row = await priced.scalar(
        select(m.AuditLog)
        .where(m.AuditLog.entity == "data_source_flags", m.AuditLog.action == "data_source.update")
        .order_by(m.AuditLog.ts)
        .limit(1)
    )
    assert row is not None and row.actor == "admin:admin@test.local"


async def test_kpis_shape(aclient: AsyncClient, priced: AsyncSession) -> None:
    user = await _auth(aclient)
    items = [{"product_id": await _pid(priced, "Tata", "Salt", 1000), "qty": 1}]
    await aclient.post("/v1/compare", json={"items": items, "pincode": PIN}, headers=user)
    k = (await aclient.get("/v1/admin/kpis", headers=EDITOR)).json()
    assert k["activation"] == {"value": 1.0, "n": 1, "target": 0.4}
    assert set(k) >= {
        "verification_rate",
        "quote_accuracy",
        "d30_retention",
        "weekly_comparisons_per_wau",
        "median_verified_saving_paise",
    }
