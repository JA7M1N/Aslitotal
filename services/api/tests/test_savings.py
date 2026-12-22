"""Prompt 15: price alerts, savings ledger, households, monthly report."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.service import latest_platform_prices
from app.db import models as m
from app.ingest.process import process_verification
from app.matching.service import rebuild_embeddings
from app.savings.alerts import evaluate_alerts
from app.savings.ledger import update_savings
from app.savings.push import LogPushSender
from app.savings.report import monthly_report
from asli_core.domain import PlatformId, VerificationStatus
from asli_core.matching.embed import HashingEncoder
from tests.support import PIN, FakeQueue, make_client
from tests.test_accuracy import _bill, _consent, _submit
from tests.test_compare import _auth, _pid

TOKEN = "ExponentPushToken[test-device-0001]"


@pytest.fixture
async def sclient(priced: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    await rebuild_embeddings(priced, HashingEncoder())
    async for c in make_client(priced, queue):
        yield c


async def _user_id(db: AsyncSession, device: str) -> str:
    uid = await db.scalar(select(m.User.id).where(m.User.auth_sub == device))
    assert uid is not None
    return str(uid)


async def _best_price(db: AsyncSession, product_id: str) -> int:
    p = await db.get(m.Product, product_id)
    assert p is not None
    prices = (await latest_platform_prices(db, [p], PIN))[product_id]
    return min(x.price_paise for x in prices if x.in_stock)


# --- alerts ------------------------------------------------------------------------------


async def test_alert_crud_and_validation(sclient: AsyncClient, priced: AsyncSession) -> None:
    h = await _auth(sclient)
    pid = await _pid(priced, "Tata", "Salt", 1000)
    r = await sclient.post(
        "/v1/alerts",
        json={"product_id": pid, "pincode": PIN, "target_price_paise": 2500},
        headers=h,
    )
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    assert r.json()["product_title"] == "Tata Salt 1 kg"
    both = await sclient.post(
        "/v1/alerts",
        json={
            "product_id": pid,
            "pincode": PIN,
            "target_price_paise": 1,
            "target_unit_price_paise": 1,
        },
        headers=h,
    )
    assert both.status_code == 422
    assert [a["id"] for a in (await sclient.get("/v1/alerts", headers=h)).json()] == [aid]
    other = await _auth(sclient, "savings-other-device-01")
    assert (await sclient.delete(f"/v1/alerts/{aid}", headers=other)).status_code == 404
    assert (await sclient.delete(f"/v1/alerts/{aid}", headers=h)).status_code == 204
    assert (await sclient.get("/v1/alerts", headers=h)).json() == []


async def test_alert_pushes_once_per_condition(sclient: AsyncClient, priced: AsyncSession) -> None:
    device = "savings-alert-device-01"
    h = await _auth(sclient, device)
    assert (
        await sclient.post("/v1/me/push-tokens", json={"token": TOKEN}, headers=h)
    ).status_code == 204
    pid = await _pid(priced, "Tata", "Salt", 1000)
    best = await _best_price(priced, pid)
    await sclient.post(
        "/v1/alerts",
        json={"product_id": pid, "pincode": PIN, "target_price_paise": best + 100},
        headers=h,
    )
    await sclient.post(  # never met: far below the current price
        "/v1/alerts",
        json={"product_id": pid, "pincode": PIN, "target_price_paise": 100},
        headers=h,
    )
    sender = LogPushSender()
    now = datetime.now(UTC)
    first = await evaluate_alerts(priced, sender, now)
    assert first.checked == 2 and len(first.notified) == 1
    assert len(sender.sent) == 1 and sender.sent[0].token == TOKEN
    assert "Tata Salt 1 kg is ₹" in sender.sent[0].body
    again = await evaluate_alerts(priced, sender, now + timedelta(hours=1))
    assert again.notified == [] and len(sender.sent) == 1  # still low: no repeat
    tomorrow = await evaluate_alerts(priced, sender, now + timedelta(hours=25))
    assert tomorrow.notified == []  # condition never re-armed, so still no repeat
    logs = list(await priced.scalars(select(m.NotificationLog.kind)))
    assert logs == ["price_alert"]


async def test_alert_text_has_30_day_low_when_discounted(
    sclient: AsyncClient, priced: AsyncSession
) -> None:
    h = await _auth(sclient, "savings-alert-device-02")
    await sclient.post("/v1/me/push-tokens", json={"token": TOKEN}, headers=h)
    pid = await _pid(priced, "Tata", "Salt", 1000)
    p = await priced.get(m.Product, pid)
    assert p is not None
    prices = (await latest_platform_prices(priced, [p], PIN))[pid]
    cheapest = min((x for x in prices if x.in_stock), key=lambda x: x.price_paise)
    # An older, lower price on the same listing, and a visible discount now.
    obs = await priced.get(m.PriceObservation, (await _latest_obs(priced, cheapest.listing_id)))
    assert obs is not None
    obs.mrp_paise = cheapest.price_paise + 1000
    priced.add(
        m.PriceObservation(
            listing_id=cheapest.listing_id,
            pincode=PIN,
            price_paise=cheapest.price_paise - 300,
            in_stock=True,
            observed_at=cheapest.observed_at - timedelta(days=10),
            source="mock",
            confidence=0.9,
        )
    )
    await priced.flush()
    await sclient.post(
        "/v1/alerts",
        json={"product_id": pid, "pincode": PIN, "target_price_paise": cheapest.price_paise},
        headers=h,
    )
    sender = LogPushSender()
    await evaluate_alerts(priced, sender)
    low = cheapest.price_paise - 300
    assert sender.sent[0].body.endswith(f"30-day low: ₹{low // 100}.") or (
        f"30-day low: ₹{low / 100:.2f}." in sender.sent[0].body
    )


async def _latest_obs(db: AsyncSession, listing_id: str) -> str:
    oid = await db.scalar(
        select(m.PriceObservation.id)
        .where(m.PriceObservation.listing_id == listing_id, m.PriceObservation.pincode == PIN)
        .order_by(m.PriceObservation.observed_at.desc())
        .limit(1)
    )
    assert oid is not None
    return str(oid)


# --- savings ledger ------------------------------------------------------------------------


async def _seed_usual(db: AsyncSession, user_id: str, platform: PlatformId, n: int) -> None:
    for i in range(n):
        db.add(
            m.Verification(
                user_id=user_id,
                platform_id=platform,
                pincode=PIN,
                status=VerificationStatus.PARSED,
                captured_at=datetime.now(UTC) - timedelta(days=5 + i),
            )
        )
    await db.flush()


async def test_savings_entry_against_usual_platform(
    sclient: AsyncClient, priced: AsyncSession
) -> None:
    device = "savings-ledger-device-01"
    h = await _auth(sclient, device)
    await _consent(sclient, h)
    uid = await _user_id(priced, device)
    await _seed_usual(priced, uid, PlatformId.BLINKIT, 3)  # usually shops on Blinkit
    text = _bill([(1, "Tata Salt 1 kg", 2800)], 3000, 5800)
    vid = await _submit(sclient, h, text)
    await process_verification(priced, vid)

    report = await update_savings(priced, None, vid)
    assert report.result == "recorded"
    entry = await priced.get(m.SavingsEntry, vid)
    assert entry is not None and entry.baseline_platform == "blinkit"
    assert entry.fees_paid_paise == 3000 and entry.fee_types == {"delivery": 3000}
    assert entry.baseline_expected_paise is not None
    assert entry.savings_paise == max(0, entry.baseline_expected_paise - 5800)
    ledger = await priced.scalar(select(m.SavingsLedger).where(m.SavingsLedger.user_id == uid))
    assert ledger is not None and ledger.savings_paise == entry.savings_paise
    assert ledger.fees_paid_paise == 3000

    # Idempotent: re-running the job doesn't double count.
    await update_savings(priced, None, vid)
    await priced.refresh(ledger)
    assert ledger.fees_paid_paise == 3000


async def test_no_savings_claimed_on_the_usual_platform(
    sclient: AsyncClient, priced: AsyncSession
) -> None:
    device = "savings-ledger-device-02"
    h = await _auth(sclient, device)
    await _consent(sclient, h)
    await _seed_usual(priced, await _user_id(priced, device), PlatformId.ZEPTO, 2)
    vid = await _submit(sclient, h, _bill([(1, "Tata Salt 1 kg", 2800)], 3000, 5800))
    await process_verification(priced, vid)
    await update_savings(priced, None, vid)
    entry = await priced.get(m.SavingsEntry, vid)
    assert entry is not None and entry.savings_paise == 0 and entry.baseline_platform is None


# --- households and monthly report --------------------------------------------------------


def _entry(vid: str, uid: str, month: str, fees: int, avoid: int, saved: int) -> m.SavingsEntry:
    return m.SavingsEntry(
        verification_id=vid,
        user_id=uid,
        month=month,
        platform_id=PlatformId.ZEPTO,
        fees_paid_paise=fees,
        avoidable_fees_paise=avoid,
        savings_paise=saved,
        fee_types={"delivery": fees},
        actual_total_paise=50000,
    )


async def _verification(db: AsyncSession, uid: str) -> str:
    v = m.Verification(user_id=uid, platform_id=PlatformId.ZEPTO, status=VerificationStatus.PARSED)
    db.add(v)
    await db.flush()
    return str(v.id)


async def test_household_roll_up_and_monthly_report(
    sclient: AsyncClient, priced: AsyncSession
) -> None:
    owner = await _auth(sclient, "household-owner-device")
    member = await _auth(sclient, "household-member-device")
    solo = await _auth(sclient, "household-solo-device-1")
    for h, tok in ((owner, "A"), (member, "B"), (solo, "C")):
        await sclient.post(
            "/v1/me/push-tokens", json={"token": f"ExponentPushToken[{tok}-xxxxxx]"}, headers=h
        )
    r = await sclient.post("/v1/households", json={"name": "Sharma home"}, headers=owner)
    assert r.status_code == 201 and r.json()["is_owner"]
    hid = r.json()["id"]
    inv = (await sclient.post(f"/v1/households/{hid}/invite", headers=owner)).json()
    assert inv["url"].endswith(inv["token"])
    joined = await sclient.post("/v1/households/join", json={"token": inv["token"]}, headers=member)
    assert joined.status_code == 200 and joined.json()["members"] == 2
    reuse = await sclient.post("/v1/households/join", json={"token": inv["token"]}, headers=solo)
    assert reuse.status_code == 410

    o_id = await _user_id(priced, "household-owner-device")
    m_id = await _user_id(priced, "household-member-device")
    s_id = await _user_id(priced, "household-solo-device-1")
    priced.add_all(
        [
            _entry(await _verification(priced, o_id), o_id, "2026-11", 6000, 3500, 1200),
            _entry(await _verification(priced, m_id), m_id, "2026-11", 4000, 0, 800),
            _entry(await _verification(priced, m_id), m_id, "2026-10", 1000, 0, 0),
            _entry(await _verification(priced, s_id), s_id, "2026-11", 2500, 0, 0),
        ]
    )
    await priced.flush()

    s = (await sclient.get("/v1/savings", headers=member)).json()
    assert s["scope"] == "household" and s["household"]["members"] == 2
    nov = s["months"][0]
    assert (nov["month"], nov["fees_paid_paise"], nov["avoidable_fees_paise"]) == (
        "2026-11",
        10000,
        3500,
    )
    assert nov["savings_paise"] == 2000 and nov["checkouts"] == 2
    assert [x["month"] for x in s["months"]] == ["2026-11", "2026-10"]

    sender = LogPushSender()
    run_at = datetime(2026, 12, 1, 3, 30, tzinfo=UTC)  # 09:00 IST on the 1st
    rep = await monthly_report(priced, sender, run_at)
    assert rep.month == "2026-11" and rep.groups == 2
    bodies = {msg.token: msg.body for msg in sender.sent}
    assert set(bodies) == {
        "ExponentPushToken[A-xxxxxx]",
        "ExponentPushToken[B-xxxxxx]",
        "ExponentPushToken[C-xxxxxx]",
    }
    assert bodies["ExponentPushToken[A-xxxxxx]"] == (
        "Your household paid ₹100 in fees (₹35 avoidable) and saved ₹20 across 2 orders."
        " Biggest fee: delivery."
    )
    assert bodies["ExponentPushToken[C-xxxxxx]"].startswith("You paid ₹25 in fees")
    assert sender.sent[0].title == "Your November savings report"
    # Running twice sends nothing new.
    again = await monthly_report(priced, sender, run_at)
    assert again.pushed_users == [] and len(sender.sent) == 3
