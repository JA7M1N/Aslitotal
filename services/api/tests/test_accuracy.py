"""Prompt 14: checkout verification against quotes, accuracy stats, reputation, public stats."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accuracy.match import match_verification_to_quote
from app.accuracy.stats import compute_accuracy_stats
from app.config import get_settings
from app.db import models as m
from app.ingest.process import process_verification
from app.matching.service import rebuild_embeddings
from asli_core.domain import PlatformId, VerificationStatus
from asli_core.matching.embed import HashingEncoder
from tests.support import PIN, FakeQueue, make_client
from tests.test_compare import _auth, _pid

IST_OFFSET = timedelta(hours=5, minutes=30)


@pytest.fixture
async def aclient(priced: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    await rebuild_embeddings(priced, HashingEncoder())
    async for c in make_client(priced, queue):
        yield c


async def _consent(c: AsyncClient, h: dict[str, str]) -> None:
    r = await c.post(
        "/v1/consents",
        json={"purpose": "contribute_prices", "version": "2026-12", "granted": True},
        headers=h,
    )
    assert r.status_code == 201


async def _submit(c: AsyncClient, h: dict[str, str], text: str, **body: Any) -> str:
    blocks = [{"text": t, "bbox": [0, i * 20, 300, 16]} for i, t in enumerate(text.splitlines())]
    r = await c.post(
        "/v1/ingest/screenshot-text",
        json={
            "captured_at": datetime.now(UTC).isoformat(),
            "pincode": PIN,
            "blocks": blocks,
            "platform_hint": "zepto",
            **body,
        },
        headers=h,
    )
    assert r.status_code == 202, r.text
    return str(r.json()["verification_id"])


def _rupees(paise: int) -> str:
    return f"₹{paise // 100}" if paise % 100 == 0 else f"₹{paise / 100:.2f}"


def _bill(lines: list[tuple[int, str, int]], fees: int, total: int) -> str:
    items = sum(t for _, _, t in lines)
    out = ["Zepto", "Cart"]
    out += [
        f"{q} x {title}  {_rupees(t)}" if q > 1 else f"{title}  {_rupees(t)}"
        for q, title, t in lines
    ]
    out += [
        f"Item Total {_rupees(items)}",
        f"Delivery Fee {_rupees(fees)}",
        f"To Pay {_rupees(total)}",
    ]
    return "\n".join(out)


async def _quote(c: AsyncClient, db: AsyncSession, h: dict[str, str]) -> dict[str, Any]:
    items = [
        {"product_id": await _pid(db, "Amul", "Taaza Toned Milk", 500), "qty": 2},
        {"product_id": await _pid(db, "Tata", "Salt", 1000), "qty": 1},
    ]
    r = await c.post(
        "/v1/compare", json={"items": items, "pincode": PIN, "include_split": False}, headers=h
    )
    assert r.status_code == 200, r.text
    return dict(r.json())


def _zepto(q: dict[str, Any]) -> dict[str, Any]:
    return next(o for o in q["options"] if o["platforms"] == ["zepto"])


async def test_verification_links_to_quote_and_computes_error(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    h = await _auth(aclient)
    await _consent(aclient, h)
    q = await _quote(aclient, priced, h)
    opt = _zepto(q)
    lines = [(ln["qty"], ln["title"], ln["line_total_paise"]) for ln in opt["lines"]]
    items = sum(t for _, _, t in lines)
    expected = opt["total_expected"]
    fees = expected - items + 300  # we under-quoted by ₹3
    vid = await _submit(aclient, h, _bill(lines, fees, items + fees), quote_id=q["quote_id"])

    report = await process_verification(priced, vid)
    assert report.quote_id == q["quote_id"] and report.consistency_ok
    res = await match_verification_to_quote(priced, vid)
    assert res.result == "linked" and res.overlap == 1.0 and res.error_paise == 300
    v = await priced.get(m.Verification, vid)
    assert v is not None and v.status == VerificationStatus.MATCHED
    assert str(v.quote_option_id) == opt["option_id"] and v.error_paise == 300

    mine = (await aclient.get("/v1/me/verifications", headers=h)).json()
    assert mine[0]["verification_id"] == vid and mine[0]["quote_link"] == "linked"
    assert mine[0]["error_paise"] == 300
    impact = (await aclient.get(f"/v1/me/verifications/{vid}/impact", headers=h)).json()
    assert impact == {"verification_id": vid, "people_helped": 1, "linked": True}


async def test_extra_qty_is_scaled_before_the_error(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    h = await _auth(aclient)
    await _consent(aclient, h)
    q = await _quote(aclient, priced, h)
    opt = _zepto(q)
    milk = next(ln for ln in opt["lines"] if "Milk" in ln["title"])
    salt = next(ln for ln in opt["lines"] if "Salt" in ln["title"])
    lines = [
        (3, milk["title"], 3 * milk["unit_price_paise"]),
        (1, salt["title"], salt["line_total_paise"]),
    ]
    items = sum(t for _, _, t in lines)
    quoted_items = milk["line_total_paise"] + salt["line_total_paise"]
    fees = opt["total_expected"] - quoted_items  # fees exactly as quoted
    vid = await _submit(aclient, h, _bill(lines, fees, items + fees), quote_id=q["quote_id"])
    await process_verification(priced, vid)
    res = await match_verification_to_quote(priced, vid)
    assert res.result == "linked" and res.error_paise == 0  # one extra milk is not an error


async def test_low_overlap_is_an_unlinked_contribution(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    h = await _auth(aclient)
    await _consent(aclient, h)
    q = await _quote(aclient, priced, h)
    text = _bill([(1, "Lay's Classic Salted Chips", 2000)], 3000, 5000)
    vid = await _submit(aclient, h, text, quote_id=q["quote_id"])
    await process_verification(priced, vid)
    res = await match_verification_to_quote(priced, vid)
    assert res.result == "unlinked" and res.reason == "low_item_overlap"
    v = await priced.get(m.Verification, vid)
    assert v is not None and v.status == VerificationStatus.PARSED and v.error_paise is None


async def test_quote_must_belong_to_the_user(aclient: AsyncClient, priced: AsyncSession) -> None:
    h = await _auth(aclient)
    q = await _quote(aclient, priced, h)
    other = await _auth(aclient, "accuracy-other-device-0001")
    await _consent(aclient, other)
    blocks = [{"text": "Zepto", "bbox": [0, 0, 1, 1]}]
    r = await aclient.post(
        "/v1/ingest/screenshot-text",
        json={
            "captured_at": datetime.now(UTC).isoformat(),
            "pincode": PIN,
            "blocks": blocks,
            "quote_id": q["quote_id"],
        },
        headers=other,
    )
    assert r.status_code == 404 and r.json()["error"]["code"] == "quote_not_found"


async def test_contributions_rate_limited_per_day(
    aclient: AsyncClient, priced: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "contributions_per_day", 2)
    h = await _auth(aclient)
    await _consent(aclient, h)
    text = _bill([(1, "Tata Salt 1 kg", 2800)], 0, 2800)
    await _submit(aclient, h, text)
    await _submit(aclient, h, text)
    blocks = [{"text": t, "bbox": [0, 0, 1, 1]} for t in text.splitlines()]
    r = await aclient.post(
        "/v1/ingest/screenshot-text",
        json={"captured_at": datetime.now(UTC).isoformat(), "pincode": PIN, "blocks": blocks},
        headers=h,
    )
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"


async def _score(db: AsyncSession, vid: str) -> float | None:
    uid = await db.scalar(select(m.Verification.user_id).where(m.Verification.id == vid))
    return await db.scalar(select(m.Contributor.score).where(m.Contributor.user_id == uid))


async def test_reputation_follows_consensus_and_consistency(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    salt = "Tata Salt 1 kg"
    scores = []
    for i, price in enumerate([2800, 2800, 2900, 2800, 9900]):
        h = await _auth(aclient, f"reputation-device-{i:04d}")
        await _consent(aclient, h)
        vid = await _submit(aclient, h, _bill([(1, salt, price)], 0, price))
        await process_verification(priced, vid)
        scores.append(await _score(priced, vid))
    # First three: no consensus yet. Fourth agrees, fifth is an outlier.
    assert scores == [0.5, 0.5, 0.5, 0.52, 0.4]

    h = await _auth(aclient, "reputation-device-0099")
    await _consent(aclient, h)
    vid = await _submit(aclient, h, "Zepto\nCart\nTata Salt 1 kg  ₹28\nItem Total ₹28\nTo Pay ₹99")
    await process_verification(priced, vid)
    assert await _score(priced, vid) == 0.45  # bill didn't add up


async def _seed_matched(
    db: AsyncSession, platform: PlatformId, errors: list[int], local_hour: int, days_ago: int = 1
) -> None:
    user = m.User(auth_provider="device", auth_sub=f"seed-{platform}-{local_hour}-{len(errors)}")
    db.add(user)
    await db.flush()
    base = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - timedelta(days=days_ago)
    at = base.replace(hour=local_hour) - IST_OFFSET  # local_hour IST, as UTC
    for i, err in enumerate(errors):
        db.add(
            m.Verification(
                user_id=user.id,
                platform_id=platform,
                pincode=PIN,
                status=VerificationStatus.MATCHED,
                captured_at=at + timedelta(minutes=i),
                actual_total_paise=20000 + err,
                error_paise=err,
                quote_link="linked",
            )
        )
    await db.flush()


async def test_stats_badges_alerts_and_public_endpoint(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    # 24 accurate late-night zepto checks, half just before and half just after midnight IST.
    await _seed_matched(priced, PlatformId.ZEPTO, [100] * 12, 23)
    await _seed_matched(priced, PlatformId.ZEPTO, [-200] * 10 + [3000] * 2, 0)
    # Blinkit is systematically under-quoted in the day band: alert.
    await _seed_matched(priced, PlatformId.BLINKIT, [2000] * 20, 12)
    # Only 3 instamart checks: never public.
    await _seed_matched(priced, PlatformId.INSTAMART, [0] * 3, 12)
    # Outside the 30-day window: ignored.
    await _seed_matched(priced, PlatformId.BB_NOW, [0] * 30, 12, days_ago=40)

    report = await compute_accuracy_stats(priced)
    assert report.cells == 3 and report.verifications == 47
    rows = {
        (r.platform_id.value, r.time_band): r
        for r in (await priced.scalars(select(m.AccuracyStat))).all()
    }
    z = rows[("zepto", "late")]
    assert (z.n, z.pct_within_1000) == (24, round(22 / 24, 4))
    assert z.mae_paise == round((1200 + 2000 + 6000) / 24) and z.bias_paise == round(
        (1200 - 2000 + 6000) / 24
    )
    assert report.alerts_opened == ["blinkit:tdr1w:day"]
    assert await priced.scalar(select(func.count()).select_from(m.AdminAlert)) == 1
    # Re-running does not open a second alert.
    assert (await compute_accuracy_stats(priced)).alerts_opened == []

    pub = (await aclient.get("/v1/public/accuracy", params={"city": "bengaluru"})).json()
    by = {p["platform_id"]: p for p in pub["platforms"]}
    assert set(by) == {"zepto", "blinkit"}  # instamart has n=3 < 5
    assert by["zepto"]["verified"] and by["zepto"]["n"] == 24
    assert set(by["zepto"]["time_bands"]) == {"late"}
    assert not by["blinkit"]["verified"] and by["blinkit"]["bias_paise"] == 2000
    assert all(c["n"] >= 5 for p in pub["platforms"] for c in [p, *p["time_bands"].values()])


async def test_badge_in_compare_follows_recomputed_stats(
    aclient: AsyncClient, priced: AsyncSession
) -> None:
    await _seed_matched(priced, PlatformId.ZEPTO, [0] * 19, 1)  # 01:00 IST: late band
    await compute_accuracy_stats(priced)
    h = await _auth(aclient)
    items = [{"product_id": await _pid(priced, "Tata", "Salt", 1000), "qty": 1}]

    async def badge() -> dict[str, Any]:
        q = (
            await aclient.post(
                "/v1/compare",
                json={
                    "items": items,
                    "pincode": PIN,
                    "local_time": "23:30",
                    "include_split": False,
                },
                headers=h,
            )
        ).json()
        return dict(_zepto(q)["accuracy_badge"])

    first = await badge()
    assert first["n"] == 19 and not first["verified"]  # one short of the threshold
    await _seed_matched(priced, PlatformId.ZEPTO, [0], 2)
    await compute_accuracy_stats(priced)
    second = await badge()
    assert second["n"] == 20 and second["verified"] and second["pct_within_10"] == 100.0
