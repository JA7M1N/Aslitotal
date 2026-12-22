"""Prompt 8: fee rule storage, publishing, immutability, caching, estimate API, drift."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import models as m
from app.db.seed import seed
from app.db.session import get_session
from app.fees.drift import detect_fee_drift
from app.fees.store import (
    PublishError,
    create_draft,
    get_active_rule_set,
    publish,
    sync_configs_from_disk,
)
from app.location.import_pincodes import import_pincodes
from app.main import create_app
from app.redis_client import get_redis
from asli_core.domain import FeeRuleStatus, PlatformId
from asli_core.fees.loader import fee_rules_dir

PINCODES = Path(__file__).resolve().parents[1] / "fixtures" / "pincodes_sample.csv"
ADMIN = {"X-Admin-Token": "test-admin-token"}


def blinkit_doc(**changes: Any) -> dict[str, Any]:
    doc = json.loads((fee_rules_dir() / "configs/blinkit/2026-11-15.1.json").read_text())
    doc.update(changes)
    return doc


async def _clear_cache() -> None:
    r = get_redis()
    keys = [k async for k in r.scan_iter("fees:active:*")]
    if keys:
        await r.delete(*keys)


@pytest.fixture
async def loaded(db: AsyncSession) -> AsyncSession:
    await seed(db)
    with PINCODES.open(newline="") as fh:
        await import_pincodes(db, fh)
    report = await sync_configs_from_disk(db)
    assert len(report.published) == 8 and report.errors == []
    await _clear_cache()
    return db


@pytest.fixture
async def client(
    loaded: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setattr(get_settings(), "admin_api_token", "test-admin-token")
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield loaded

    app.dependency_overrides[get_session] = _session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c
    await _clear_cache()


async def test_sync_is_idempotent(loaded: AsyncSession) -> None:
    report = await sync_configs_from_disk(loaded)
    assert report.published == [] and len(report.skipped) == 8
    active = await loaded.scalar(
        select(func.count())
        .select_from(m.FeeRuleSet)
        .where(m.FeeRuleSet.status == FeeRuleStatus.ACTIVE)
    )
    assert active == 8


async def test_publish_retires_previous_and_audits(loaded: AsyncSession) -> None:
    draft = await create_draft(loaded, blinkit_doc(version="2026-12-01.1"), author="tester")
    assert draft.status == FeeRuleStatus.DRAFT
    with pytest.raises(PublishError):
        await create_draft(loaded, blinkit_doc(version="2026-12-01.1"), author="tester")
    await publish(loaded, str(draft.id), actor="tester")
    rows = (
        await loaded.scalars(
            select(m.FeeRuleSet)
            .where(m.FeeRuleSet.platform_id == PlatformId.BLINKIT)
            .order_by(m.FeeRuleSet.version)
        )
    ).all()
    assert [(r.version, r.status) for r in rows] == [
        ("2026-11-15.1", FeeRuleStatus.RETIRED),
        ("2026-12-01.1", FeeRuleStatus.ACTIVE),
    ]
    assert rows[0].effective_to is not None
    audit = await loaded.scalar(select(m.AuditLog).where(m.AuditLog.entity_id == str(draft.id)))
    assert audit is not None and audit.diff["retired"] == ["2026-11-15.1"]
    with pytest.raises(PublishError):
        await publish(loaded, str(draft.id), actor="tester")


async def test_city_scope_coexists_with_national(loaded: AsyncSession) -> None:
    doc = blinkit_doc(version="2026-12-02.1", scope={"city": "Bengaluru", "pincodes": []})
    draft = await create_draft(loaded, doc, author="tester")
    await publish(loaded, str(draft.id), actor="tester")
    statuses = (
        await loaded.scalars(
            select(m.FeeRuleSet.status).where(m.FeeRuleSet.platform_id == PlatformId.BLINKIT)
        )
    ).all()
    assert sorted(statuses) == [FeeRuleStatus.ACTIVE, FeeRuleStatus.ACTIVE]
    rs = await get_active_rule_set(loaded, PlatformId.BLINKIT, "560034", "Bengaluru")
    assert rs is not None and rs.version == "2026-12-02.1"
    rs = await get_active_rule_set(loaded, PlatformId.BLINKIT, "400001", "Mumbai")
    assert rs is not None and rs.version == "2026-11-15.1"


async def test_one_active_per_scope_enforced_by_db(loaded: AsyncSession) -> None:
    draft = await create_draft(loaded, blinkit_doc(version="2026-12-03.1"), author="tester")
    draft.status = FeeRuleStatus.ACTIVE
    with pytest.raises(IntegrityError):
        async with loaded.begin_nested():
            await loaded.flush()


async def test_published_versions_are_immutable(loaded: AsyncSession) -> None:
    with pytest.raises(DBAPIError, match="cannot be edited"):
        async with loaded.begin_nested():
            await loaded.execute(
                text("UPDATE fee_rule_sets SET config = '{}'::jsonb WHERE platform_id = 'zepto'")
            )


async def test_cache_invalidated_on_publish(loaded: AsyncSession) -> None:
    redis = get_redis()
    rs = await get_active_rule_set(loaded, PlatformId.BLINKIT, "560034", "Bengaluru", redis=redis)
    assert rs is not None and rs.version == "2026-11-15.1"
    assert await redis.get("fees:active:blinkit:Bengaluru:560034")
    draft = await create_draft(loaded, blinkit_doc(version="2026-12-04.1"), author="tester")
    await publish(loaded, str(draft.id), actor="tester", redis=redis)
    assert await redis.get("fees:active:blinkit:Bengaluru:560034") is None
    rs = await get_active_rule_set(loaded, PlatformId.BLINKIT, "560034", "Bengaluru", redis=redis)
    assert rs is not None and rs.version == "2026-12-04.1"


async def test_admin_api(client: AsyncClient) -> None:
    r = await client.get("/v1/admin/fee-rules")
    assert r.status_code == 401
    r = await client.get("/v1/admin/fee-rules?platform=zepto", headers=ADMIN)
    assert [x["version"] for x in r.json()] == ["2026-11-15.1"]
    r = await client.get(f"/v1/admin/fee-rules/{r.json()[0]['id']}", headers=ADMIN)
    assert r.json()["config"]["platform"] == "zepto"

    bad = blinkit_doc(version="nope")
    r = await client.post("/v1/admin/fee-rules", json=bad, headers=ADMIN)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_fee_config"
    r = await client.post("/v1/admin/fee-rules", json=blinkit_doc(), headers=ADMIN)
    assert r.status_code == 409

    r = await client.post(
        "/v1/admin/fee-rules", json=blinkit_doc(version="2026-12-05.1"), headers=ADMIN
    )
    assert r.status_code == 201 and r.json()["status"] == "draft"
    rid = r.json()["id"]
    r = await client.post(f"/v1/admin/fee-rules/{rid}/publish", headers=ADMIN)
    assert r.status_code == 200 and r.json()["status"] == "active"
    r = await client.post(f"/v1/admin/fee-rules/{rid}/publish", headers=ADMIN)
    assert r.status_code == 409


async def test_estimate_endpoint(client: AsyncClient) -> None:
    r = await client.get(
        "/v1/fees/estimate",
        params={
            "platform": "blinkit",
            "pincode": "560034",
            "subtotal_paise": 8900,
            "local_time": "23:30",
            "conditions_unknown": "false",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rule_set_version"] == "2026-11-15.1" and body["rule_set_id"]
    assert (body["total_min"], body["total_expected"], body["total_max"]) == (9400, 10200, 10900)
    assert body["threshold_gap_paise"] == {"delivery": 11000, "small_cart": 1000}
    r = await client.get(
        "/v1/fees/estimate",
        params={"platform": "dmart_ready", "pincode": "560034", "subtotal_paise": 30000},
    )
    assert r.json()["meets_min_order"] is False and r.json()["pickup_available"] is True
    r = await client.get(
        "/v1/fees/estimate", params={"platform": "zepto", "pincode": "999999", "subtotal_paise": 1}
    )
    assert r.status_code == 404


async def test_drift_detector(loaded: AsyncSession) -> None:
    now = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

    def obs(
        amount: int, n: int, fee_type: str = "delivery", platform: PlatformId = PlatformId.BLINKIT
    ) -> None:
        for i in range(n):
            loaded.add(
                m.FeeObservation(
                    platform_id=platform,
                    pincode="560034",
                    fee_type=fee_type,
                    amount_paise=amount,
                    cart_subtotal_paise=15000,
                    observed_local_time="13:00",
                    condition_tags=[],
                    observed_at=now - timedelta(hours=i + 1),
                )
            )

    obs(3000, 3)  # matches the ₹30 rule
    obs(4500, 4)  # outside: delivery now ₹45 -> 4/7 = 57% outside
    obs(900, 6, "handling")  # all inside
    obs(3000, 2, "delivery", PlatformId.ZEPTO)  # too few samples
    loaded.add(  # older than 7 days: ignored
        m.FeeObservation(
            platform_id=PlatformId.BLINKIT,
            pincode="560034",
            fee_type="handling",
            amount_paise=5000,
            cart_subtotal_paise=15000,
            observed_local_time="13:00",
            condition_tags=[],
            observed_at=now - timedelta(days=8),
        )
    )
    await loaded.flush()
    report = await detect_fee_drift(loaded, now=now)
    assert report.checked == 15
    assert report.alerts == [("blinkit", "Bengaluru", "delivery")]
    alert = await loaded.scalar(select(m.FeeDriftAlert))
    assert alert is not None and (alert.sample_count, alert.outside_count) == (7, 4)
    assert len(alert.example_ids) == 4 and alert.rule_set_version == "2026-11-15.1"
    again = await detect_fee_drift(loaded, now=now)
    assert again.alerts == []  # open alert updated, not duplicated
    n = await loaded.scalar(select(func.count()).select_from(m.FeeDriftAlert))
    assert n == 1
