"""Prompt 19: consent texts, data export, account deletion, retention, log scrubbing."""

import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import models as m
from app.db.session import get_session
from app.jobs import get_job_queue
from app.logging_filters import ScrubFilter, scrub_text, sentry_before_send
from app.main import create_app
from app.privacy.consent_texts import load_texts, parse
from app.privacy.deletion import FINALIZE_AFTER_DAYS, finalize_deletions
from app.privacy.export import build_user_export
from app.privacy.retention import run_retention
from app.storage import get_store
from asli_core.domain import ConsentPurpose, PlatformId
from tests.support import PIN, FakeQueue


class Store:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []

    def presign_put(self, key: str, content_type: str, expires_in: int) -> str:
        return f"https://s3.test/{key}"

    def presign_get(self, key: str, expires_in: int) -> str:
        return f"https://s3.test/{key}?signed=1"

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = data

    def delete(self, key: str) -> None:
        self.deleted.append(key)
        self.objects.pop(key, None)


@pytest.fixture
def store() -> Store:
    return Store()


@pytest.fixture
async def pclient(
    priced: AsyncSession, queue: FakeQueue, store: Store
) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield priced

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_store] = lambda: store
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


async def _sign_in(c: AsyncClient, device: str = "privacy-test-device-0001") -> dict[str, Any]:
    r = await c.post("/v1/auth/device", json={"device_id": device})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def _bearer(tokens: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def _user_id(db: AsyncSession, device: str = "privacy-test-device-0001") -> str:
    uid = await db.scalar(select(m.User.id).where(m.User.auth_sub == device))
    assert uid is not None
    return str(uid)


async def _contribute(db: AsyncSession, user_id: str, n: int = 2) -> list[m.Verification]:
    listing = await db.scalar(
        select(m.PlatformListing).where(m.PlatformListing.product_id.is_not(None)).limit(1)
    )
    assert listing is not None
    out = []
    for i in range(n):
        v = m.Verification(
            user_id=user_id,
            platform_id=PlatformId.ZEPTO,
            status="parsed",
            pincode=PIN,
            image_key=f"screenshots/{user_id}/{i}.jpg",
            raw_blocks={"lines": ["Item total ₹250"]},
            parsed={"total_paise": 25000},
            actual_total_paise=25000,
        )
        db.add(v)
        await db.flush()
        db.add(
            m.PriceObservation(
                listing_id=listing.id,
                pincode=PIN,
                price_paise=4500 + i,
                in_stock=True,
                observed_at=datetime.now(UTC),
                source="contributed",
                source_ref=str(v.id),
                confidence=0.9,
                contributor_user_id=user_id,
            )
        )
        out.append(v)
    db.add(m.PushToken(user_id=user_id, token=f"ExponentPushToken[{user_id}]", platform="android"))
    db.add(m.Address(user_id=user_id, pincode=PIN, label="Home"))
    await db.flush()
    return out


# --- consent -----------------------------------------------------------------------------------


async def test_consent_texts_and_my_consents(pclient: AsyncClient) -> None:
    r = await pclient.get("/v1/consents/texts")
    assert r.status_code == 200
    purposes = {t["purpose"]: t for t in r.json()}
    assert set(purposes) == {p.value for p in ConsentPurpose}
    assert all(t["version"] and t["title"] and t["body_md"] for t in purposes.values())
    assert set(load_texts()) == set(ConsentPurpose)
    with pytest.raises(ValueError):
        parse("no front matter")

    h = _bearer(await _sign_in(pclient))
    for purpose, granted in (("contribute_prices", True), ("analytics", False)):
        v = purposes[purpose]["version"]
        body = {"purpose": purpose, "version": v, "granted": granted}
        assert (await pclient.post("/v1/consents", json=body, headers=h)).status_code == 201
    mine = {
        c["purpose"]: c["granted"] for c in (await pclient.get("/v1/me/consents", headers=h)).json()
    }
    assert mine == {"contribute_prices": True, "analytics": False}


async def test_withdrawing_b2b_consent_excludes_past_data(priced: AsyncSession) -> None:
    db = priced
    u = m.User(auth_provider="anonymous", auth_sub="b2b-withdraw-test")
    db.add(u)
    await db.flush()
    t0 = datetime.now(UTC)
    db.add(m.Consent(user_id=u.id, purpose="b2b_aggregate", version="v1", granted=True, ts=t0))
    await _contribute(db, str(u.id), 1)

    async def eligible() -> int:
        n = await db.scalar(
            text("SELECT count(*) FROM b2b_eligible_observations WHERE contributor_user_id = :u"),
            {"u": u.id},
        )
        return int(n or 0)

    assert await eligible() == 1
    db.add(
        m.Consent(
            user_id=u.id,
            purpose="b2b_aggregate",
            version="v1",
            granted=False,
            ts=t0 + timedelta(seconds=1),
        )
    )
    await db.flush()
    assert await eligible() == 0


# --- export ------------------------------------------------------------------------------------


async def test_export_my_data(
    pclient: AsyncClient, priced: AsyncSession, queue: FakeQueue, store: Store
) -> None:
    h = _bearer(await _sign_in(pclient))
    uid = await _user_id(priced)
    await _contribute(priced, uid, 2)
    assert (await pclient.get("/v1/me/export", headers=h)).json()["status"] == "none"

    r = await pclient.post("/v1/me/export", headers=h)
    assert r.status_code == 202
    eid = r.json()["export_id"]
    assert ("build_user_export", (eid,)) in queue.jobs

    exp = await build_user_export(priced, eid, store)  # type: ignore[arg-type]
    assert exp.status == "done" and exp.object_key in store.objects
    data = json.loads(store.objects[exp.object_key])
    assert data["user"]["id"] == uid and "auth_sub" not in data["user"]
    assert len(data["verifications"]) == 2 and len(data["price_contributions"]) == 2
    dumped = json.dumps(data)
    assert "screenshots/" not in dumped and "Item total" not in dumped  # no image keys, raw OCR
    assert "ExponentPushToken" not in dumped
    assert data["addresses"][0]["pincode"] == PIN

    r = await pclient.get("/v1/me/export", headers=h)
    assert r.json()["status"] == "done" and r.json()["download_url"].endswith("signed=1")
    for _ in range(2):
        await pclient.post("/v1/me/export", headers=h)
    assert (await pclient.post("/v1/me/export", headers=h)).status_code == 429


# --- deletion ----------------------------------------------------------------------------------


async def test_delete_account_anonymises_and_revokes(
    pclient: AsyncClient, priced: AsyncSession, store: Store
) -> None:
    db = priced
    tokens = await _sign_in(pclient)
    h = _bearer(tokens)
    uid = await _user_id(db)
    vers = await _contribute(db, uid, 2)
    await pclient.post(
        "/v1/consents",
        json={"purpose": "b2b_aggregate", "version": "2026-12", "granted": True},
        headers=h,
    )

    r = await pclient.delete("/v1/me", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deleted"] and body["images_deleted"] == 2

    # Images gone, raw OCR cleared, parsed facts kept without the user id.
    assert (
        sorted(store.deleted) == sorted(v.image_key or "" for v in vers) or len(store.deleted) == 2
    )
    for v in vers:
        await db.refresh(v)
        assert v.user_id is None and v.image_key is None and v.raw_blocks is None
        assert v.image_deleted_at is not None and v.actual_total_paise == 25000
    contributed = (
        await db.scalars(
            select(m.PriceObservation).where(
                m.PriceObservation.source_ref.in_([str(v.id) for v in vers])
            )
        )
    ).all()
    assert len(contributed) == 2 and all(o.contributor_user_id is None for o in contributed)
    for model in (m.PushToken, m.Address):
        n = await db.scalar(select(func.count()).select_from(model).where(model.user_id == uid))
        assert n == 0
    user = await db.get(m.User, uid)
    assert user is not None and user.deleted_at is not None and user.auth_provider == "deleted"
    latest = await db.scalar(
        select(m.Consent.granted)
        .where(m.Consent.user_id == uid, m.Consent.purpose == "b2b_aggregate")
        .order_by(m.Consent.ts.desc())
        .limit(1)
    )
    assert latest is False
    audit = await db.scalar(select(m.AuditLog).where(m.AuditLog.entity_id == uid))
    assert audit is not None and audit.action == "account.delete"

    # Every token stops working.
    assert (await pclient.get("/v1/me/consents", headers=h)).status_code == 401
    r = await pclient.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 401
    # The same device can start a fresh, empty account.
    fresh = await _sign_in(pclient)
    assert (await pclient.get("/v1/me/consents", headers=_bearer(fresh))).json() == []

    # Remaining records are removed after 30 days.
    assert (
        await finalize_deletions(db, now=datetime.now(UTC) + timedelta(days=29))
    ).users_removed == 0
    rep = await finalize_deletions(
        db, now=datetime.now(UTC) + timedelta(days=FINALIZE_AFTER_DAYS + 1)
    )
    assert rep.users_removed == 1
    db.expire_all()
    assert await db.get(m.User, uid) is None
    n = await db.scalar(select(func.count()).select_from(m.Consent).where(m.Consent.user_id == uid))
    assert n == 0


# --- retention ---------------------------------------------------------------------------------


async def test_retention_sweep_with_frozen_clock(priced: AsyncSession, store: Store) -> None:
    db = priced
    now = datetime(2027, 6, 1, 3, 30, tzinfo=UTC)
    u = m.User(auth_provider="anonymous", auth_sub="retention-test-device")
    db.add(u)
    await db.flush()

    def ago(days: float) -> datetime:
        return now - timedelta(days=days)

    old_q = m.Quote(user_id=u.id, pincode=PIN, context={}, created_at=ago(181))
    new_q = m.Quote(user_id=u.id, pincode=PIN, context={}, created_at=ago(179))
    db.add_all([old_q, new_q])
    await db.flush()
    db.add_all(
        [
            m.AffiliateClick(
                user_id=u.id, platform_id=PlatformId.ZEPTO, click_ref="old", ts=ago(400)
            ),
            m.AffiliateClick(
                user_id=u.id, platform_id=PlatformId.ZEPTO, click_ref="new", ts=ago(390)
            ),
            m.NotificationLog(user_id=u.id, kind="price_alert", ref="a", sent_at=ago(400)),
            m.NotificationLog(user_id=u.id, kind="price_alert", ref="b", sent_at=ago(10)),
            m.DataExport(
                user_id=u.id, status="done", object_key="user-exports/x.json", created_at=ago(8)
            ),
            m.DataExport(
                user_id=u.id, status="done", object_key="user-exports/y.json", created_at=ago(2)
            ),
        ]
    )
    shot_old = m.Verification(
        user_id=u.id,
        status="parsed",
        image_key="screenshots/a.jpg",
        raw_blocks={"x": 1},
        created_at=ago(8),
    )
    text_old = m.Verification(
        user_id=u.id, status="parsed", raw_blocks={"x": 1}, created_at=ago(31)
    )
    db.add_all([shot_old, text_old])
    gone = m.User(auth_provider="deleted", auth_sub="gone", deleted_at=ago(31))
    db.add(gone)
    await db.flush()

    rep = await run_retention(db, store, now=now, settings=Settings(environment="test"))  # type: ignore[arg-type]
    assert rep.images == {"images_deleted": 1, "raw_text_cleared": 1, "errors": 0}
    assert (rep.quotes_deleted, rep.affiliate_clicks_deleted) == (1, 1)
    assert (rep.notification_logs_deleted, rep.user_exports_deleted) == (1, 1)
    assert rep.accounts_finalized == 1
    assert "screenshots/a.jpg" in store.deleted and "user-exports/x.json" in store.deleted
    await db.refresh(shot_old)
    await db.refresh(text_old)
    assert shot_old.image_key is None and shot_old.raw_blocks is not None  # text kept until day 30
    assert text_old.raw_blocks is None
    old_id, new_id = old_q.id, new_q.id
    db.expire_all()
    assert await db.get(m.Quote, old_id) is None and await db.get(m.Quote, new_id) is not None

    again = await run_retention(db, store, now=now, settings=Settings(environment="test"))  # type: ignore[arg-type]
    assert again.quotes_deleted == 0 and again.images["images_deleted"] == 0


# --- log scrubbing -----------------------------------------------------------------------------

SAMPLES = [
    ("call me on +91 98765 43210 please", "call me on [phone] please"),
    ("phone=9876543210", "phone=[phone]"),
    ("alt 09876-543210", "alt [phone]"),
    ("mail priya.k+qc@example.co.in now", "mail [email] now"),
    (
        "GET /v1/location/resolve?lat=12.937123&lng=77.626811",
        "GET /v1/location/resolve?lat=12.937&lng=77.627",
    ),
    (
        '{"latitude": 12.9716123, "longitude": 77.5946456}',
        '{"latitude": 12.972, "longitude": 77.595}',
    ),
    ("at 12.971599, 77.594566 drop", "at [coords] drop"),
    ("order total ₹1234.50 for 2 items", "order total ₹1234.50 for 2 items"),
    ("pincode 560034 order 1234567890123", "pincode 560034 order 1234567890123"),
]


@pytest.mark.parametrize(("raw", "clean"), SAMPLES)
def test_scrub_text_samples(raw: str, clean: str) -> None:
    assert scrub_text(raw) == clean


def test_log_filter_scrubs_message_and_args(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("app.test_privacy")
    logger.addFilter(ScrubFilter())
    with caplog.at_level(logging.INFO, logger="app.test_privacy"):
        logger.info("user %s at %s", "someone@example.com", {"phone": "+919876543210"})
    msg = caplog.records[-1].getMessage()
    assert "someone@example.com" not in msg and "9876543210" not in msg
    assert "[email]" in msg and "[phone]" in msg


def test_sentry_before_send_scrubs_event() -> None:
    event = {
        "message": "failed for 9876543210",
        "request": {
            "url": "http://api/v1/location/resolve?lat=12.93712&lng=77.62681",
            "headers": {"Authorization": "Bearer abc", "X-Api-Key": "asli_b2b_x", "Accept": "json"},
            "cookies": {"s": "1"},
            "data": {"ocr": "Deliver to Priya, 98765 43210"},
        },
        "user": {"id": "u1", "email": "a@b.co", "ip_address": "1.2.3.4"},
        "exception": {"values": [{"value": "bad email x@y.com"}]},
        "extra": {"nested": [{"coords": "12.971599, 77.594566"}]},
    }
    out = sentry_before_send(event)
    s = json.dumps(out)
    for leaked in (
        "9876543210",
        "Bearer abc",
        "asli_b2b_x",
        "x@y.com",
        "a@b.co",
        "1.2.3.4",
        "Priya",
    ):
        assert leaked not in s
    assert out["request"]["headers"]["Accept"] == "json"
    assert out["user"] == {"id": "u1"}
    assert "lat=12.937" in out["request"]["url"] and "[coords]" in s
