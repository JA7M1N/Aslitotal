"""Prompt 6: consent-gated screenshot-text ingestion, parse_verification and purge_images."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models as m
from app.db.seed import seed
from app.db.session import get_session
from app.ingest.process import contrib_ref, process_verification
from app.ingest.retention import purge_images
from app.jobs import get_job_queue
from app.location.import_pincodes import import_pincodes
from app.main import create_app
from app.storage import get_store
from asli_core.domain import CoverageStatus, PlatformId, PriceSource, VerificationStatus
from asli_core.parsing.llm import LLMCheckout
from asli_core.parsing.redact import contains_pii

PINCODES = Path(__file__).resolve().parents[1] / "fixtures" / "pincodes_sample.csv"
SAMPLES = Path(__file__).resolve().parents[3] / (
    "apps/mobile/src/features/ocr/__fixtures__/ocr_samples.json"
)
DEVICE = {"X-Device-Id": "test-device-0001-abcdef"}
ZEPTO_LATE_NIGHT = """Zepto
Cart
2 x Maggi 2-Minute Masala Noodles 70 g  ₹28
Lay's Magic Masala 52 g  ₹20
Item Total ₹48
Delivery Fee ₹30
Late Night Fee ₹35
To Pay ₹113"""
BROKEN = """blinkit
Bill details
Item total ₹100
Delivery charge ₹25
Grand total ₹300"""


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue(self, function: str, *args: Any) -> None:
        self.jobs.append((function, args))


class FakeStore:
    def __init__(self, fail: bool = False) -> None:
        self.deleted: list[str] = []
        self.fail = fail

    def presign_put(self, key: str, content_type: str, expires_in: int) -> str:
        return f"http://s3.test/bucket/{key}?X-Amz-Expires={expires_in}"

    def delete(self, key: str) -> None:
        if self.fail:
            raise RuntimeError("storage down")
        self.deleted.append(key)


@pytest.fixture
async def loaded(db: AsyncSession) -> AsyncSession:
    await seed(db)
    with PINCODES.open(newline="") as fh:
        await import_pincodes(db, fh)
    return db


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
async def client(loaded: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield loaded

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_store] = lambda: FakeStore()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


def _blocks(text: str) -> list[dict[str, Any]]:
    return [{"text": t, "bbox": [0, i * 20, 300, 16]} for i, t in enumerate(text.splitlines())]


async def _consent(client: AsyncClient, granted: bool = True) -> None:
    r = await client.post(
        "/v1/consents",
        json={"purpose": "contribute_prices", "version": "2026-12", "granted": granted},
        headers=DEVICE,
    )
    assert r.status_code == 201, r.text


def _payload(text: str, **kw: Any) -> dict[str, Any]:
    return {
        "captured_at": datetime.now(UTC).isoformat(),
        "pincode": "560034",
        "blocks": _blocks(text),
        **kw,
    }


# --- API -----------------------------------------------------------------------------------


async def test_requires_device_id_and_consent(client: AsyncClient) -> None:
    r = await client.post("/v1/ingest/screenshot-text", json=_payload(ZEPTO_LATE_NIGHT))
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    r = await client.post(
        "/v1/ingest/screenshot-text", json=_payload(ZEPTO_LATE_NIGHT), headers=DEVICE
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
    await _consent(client, granted=True)
    await _consent(client, granted=False)  # withdrawal wins
    r = await client.post(
        "/v1/ingest/screenshot-text", json=_payload(ZEPTO_LATE_NIGHT), headers=DEVICE
    )
    assert r.status_code == 403
    r = await client.get("/v1/consents", headers=DEVICE)
    assert [c["granted"] for c in r.json()] == [False]


async def test_screenshot_text_creates_pending_and_enqueues(
    client: AsyncClient, loaded: AsyncSession, queue: FakeQueue
) -> None:
    await _consent(client)
    r = await client.post(
        "/v1/ingest/screenshot-text",
        json=_payload(ZEPTO_LATE_NIGHT, platform_hint="zepto"),
        headers=DEVICE,
    )
    assert r.status_code == 202, r.text
    vid = r.json()["verification_id"]
    assert queue.jobs == [("parse_verification", (vid,))]
    v = await loaded.get(m.Verification, vid)
    assert v is not None and v.status == VerificationStatus.PENDING and v.pincode == "560034"
    assert v.image_key is None

    r = await client.get(f"/v1/ingest/verifications/{vid}", headers=DEVICE)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    other = {"X-Device-Id": "someone-else-0000000"}
    r = await client.get(f"/v1/ingest/verifications/{vid}", headers=other)
    assert r.status_code == 404


async def test_server_side_redaction_no_pii_stored(
    client: AsyncClient, loaded: AsyncSession
) -> None:
    """Even if the app sent raw text, no phone/email/address text is stored."""
    await _consent(client)
    for case in json.loads(SAMPLES.read_text(encoding="utf-8")):
        r = await client.post(
            "/v1/ingest/screenshot-text",
            json={**_payload("\n".join(case["lines"])), "pincode": case["pincode"]},
            headers=DEVICE,
        )
        assert r.status_code == 202, r.text
        v = await loaded.get(m.Verification, r.json()["verification_id"])
        assert v is not None
        stored = [b["text"] for b in v.raw_blocks]
        assert stored == case["expected"]
        assert not contains_pii("\n".join(stored))


async def test_validation(client: AsyncClient) -> None:
    await _consent(client)
    r = await client.post(
        "/v1/ingest/screenshot-text", json=_payload("x", pincode="999999"), headers=DEVICE
    )
    assert r.status_code == 404 and r.json()["error"]["code"] == "unknown_pincode"
    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    r = await client.post(
        "/v1/ingest/screenshot-text", json=_payload("x", captured_at=future), headers=DEVICE
    )
    assert r.status_code == 422
    r = await client.post(
        "/v1/ingest/screenshot-text",
        json=_payload("x", image_upload_id="../../etc/passwd"),
        headers=DEVICE,
    )
    assert r.status_code == 422


async def test_image_upload_url_and_link(client: AsyncClient, loaded: AsyncSession) -> None:
    r = await client.post("/v1/ingest/image-upload-url", headers=DEVICE)
    assert r.status_code == 403
    await _consent(client)
    r = await client.post("/v1/ingest/image-upload-url", headers=DEVICE)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["retention_days"] == 7 and body["method"] == "PUT"
    assert f"screenshots/{body['upload_id']}.jpg" in body["url"]
    r = await client.post(
        "/v1/ingest/screenshot-text",
        json=_payload(ZEPTO_LATE_NIGHT, image_upload_id=body["upload_id"]),
        headers=DEVICE,
    )
    v = await loaded.get(m.Verification, r.json()["verification_id"])
    assert v is not None and v.image_key == f"screenshots/{body['upload_id']}.jpg"


# --- parse_verification --------------------------------------------------------------------


async def _pending(
    db: AsyncSession,
    text: str,
    *,
    hint: PlatformId | None = None,
    captured_at: datetime | None = None,
) -> m.Verification:
    user = m.User(auth_provider="anonymous", auth_sub="worker-test-device-01")
    db.add(user)
    await db.flush()
    v = m.Verification(
        user_id=user.id,
        platform_id=hint,
        status=VerificationStatus.PENDING,
        pincode="560034",
        captured_at=captured_at or datetime(2026, 12, 14, 18, 15, tzinfo=UTC),  # 23:45 IST
        raw_blocks=_blocks(text),
    )
    db.add(v)
    await db.flush()
    return v


async def test_parse_verification_writes_facts(loaded: AsyncSession) -> None:
    v = await _pending(loaded, ZEPTO_LATE_NIGHT)
    report = await process_verification(loaded, str(v.id), reputation=0.5)
    assert report.status == "parsed" and report.platform_id == "zepto"
    assert report.consistency_ok and not report.needs_review
    assert (report.fee_observations, report.price_observations) == (2, 2)
    await loaded.refresh(v)
    assert v.status == VerificationStatus.PARSED and v.actual_total_paise == 11300
    assert v.parsed["grand_total_paise"] == 11300 and v.parse_confidence == 0.9

    fees = (
        await loaded.scalars(
            select(m.FeeObservation).where(m.FeeObservation.verification_id == v.id)
        )
    ).all()
    by_type = {f.fee_type: f for f in fees}
    assert by_type["late_night"].amount_paise == 3500
    assert by_type["delivery"].cart_subtotal_paise == 4800
    assert by_type["delivery"].observed_local_time == "23:45"
    assert "late_night_window" in by_type["delivery"].condition_tags

    prices = (
        await loaded.scalars(
            select(m.PriceObservation).where(
                m.PriceObservation.source_ref == f"verification:{v.id}"
            )
        )
    ).all()
    assert sorted(p.price_paise for p in prices) == [1400, 2000]  # Maggi 2 x 14, Lay's 20
    assert {p.source for p in prices} == {PriceSource.CONTRIBUTED}
    assert {p.confidence for p in prices} == {0.45}
    listing = await loaded.scalar(
        select(m.PlatformListing).where(
            m.PlatformListing.platform_ref == contrib_ref("Lay's Magic Masala 52 g")
        )
    )
    assert listing is not None and listing.product_id is None

    cov = await loaded.get(m.PlatformCoverage, (PlatformId.ZEPTO, "560034"))
    assert cov is not None and cov.status == CoverageStatus.SERVICEABLE

    again = await process_verification(loaded, str(v.id))
    assert again.status == "parsed" and again.fee_observations == 0  # idempotent


async def test_broken_total_goes_to_review(loaded: AsyncSession) -> None:
    v = await _pending(loaded, BROKEN)
    report = await process_verification(loaded, str(v.id))
    assert report.needs_review and not report.consistency_ok
    assert (report.fee_observations, report.price_observations) == (0, 0)
    n = await loaded.scalar(
        select(func.count())
        .select_from(m.FeeObservation)
        .where(m.FeeObservation.verification_id == v.id)
    )
    assert n == 0
    await loaded.refresh(v)
    assert v.needs_review and v.parse_confidence is not None and v.parse_confidence < 0.5


async def test_llm_fallback_used_only_when_consistent(loaded: AsyncSession) -> None:
    fixed = LLMCheckout.model_validate(
        {
            "platform_id": "blinkit",
            "items": [],
            "item_total_paise": 27500,
            "fees": [
                {
                    "fee_type": "delivery",
                    "label_raw": "Delivery charge",
                    "amount_paise": 2500,
                    "waived": False,
                }
            ],
            "discounts": [],
            "grand_total_paise": 30000,
            "membership_hint": None,
        }
    )
    calls: list[str] = []

    async def parse(**kw: Any) -> Any:
        calls.append(kw["messages"][0]["content"])
        return SimpleNamespace(stop_reason="end_turn", parsed_output=fixed)

    client: Any = SimpleNamespace(messages=SimpleNamespace(parse=parse))
    v = await _pending(loaded, BROKEN)
    report = await process_verification(loaded, str(v.id), llm_client=client)
    assert calls and "Grand total ₹300" in calls[0]
    assert report.method == "llm" and report.consistency_ok and report.fee_observations == 1


# --- purge_images --------------------------------------------------------------------------


async def test_purge_images_7_days_and_raw_text_30_days(loaded: AsyncSession) -> None:
    created = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    old = await _pending(loaded, ZEPTO_LATE_NIGHT)
    old.image_key, old.created_at = "screenshots/old.jpg", created
    await loaded.flush()
    store = FakeStore()

    # Day 6: nothing purged.
    report = await purge_images(loaded, store, now=created + timedelta(days=6, hours=23))
    assert (report.images_deleted, report.raw_text_cleared) == (0, 0)

    # Day 8: storage failure keeps the key for a retry.
    failing = FakeStore(fail=True)
    report = await purge_images(loaded, failing, now=created + timedelta(days=8))
    assert report.errors == 1 and old.image_key == "screenshots/old.jpg"

    now = created + timedelta(days=8)
    report = await purge_images(loaded, store, now=now)
    assert (report.images_deleted, report.raw_text_cleared) == (1, 0)
    assert store.deleted == ["screenshots/old.jpg"]
    await loaded.refresh(old)
    assert old.image_key is None and old.raw_blocks is not None and old.image_deleted_at == now

    # Raw OCR text is kept for 30 days, then cleared.
    report = await purge_images(loaded, store, now=created + timedelta(days=29, hours=23))
    assert (report.images_deleted, report.raw_text_cleared) == (0, 0)
    now = created + timedelta(days=31)
    report = await purge_images(loaded, store, now=now)
    assert (report.images_deleted, report.raw_text_cleared) == (0, 1)
    await loaded.refresh(old)
    assert old.raw_blocks is None
    sql_null = await loaded.scalar(
        select(m.Verification.raw_blocks.is_(None)).where(m.Verification.id == old.id)
    )
    assert sql_null is True
    # Parsed facts survive the purge; a second run is a no-op.
    report = await purge_images(loaded, store, now=now + timedelta(days=1))
    assert (report.images_deleted, report.raw_text_cleared) == (0, 0)
