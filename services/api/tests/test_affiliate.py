"""Prompt 17: affiliate link wrapping, postbacks, CSV import, report, sponsored isolation."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate.networks import CuelinksNetwork, PostbackError, rupees_to_paise
from app.compare.service import AFFILIATE_DISCLOSURE
from app.config import get_settings
from app.db import models as m
from asli_core.domain import PlatformId
from tests.support import PIN, admin_headers
from tests.test_compare import _auth, _items, _pid

ADMIN = admin_headers("admin", "admin@test.local")
EDITOR = admin_headers("editor")
TEMPLATE = (
    "https://linksredirect.example/?cid={publisher_id}&source=linkkit&url={url}&subid={sub_id}"
)


@pytest.fixture
def cuelinks(monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "cuelinks_link_template", TEMPLATE)
    monkeypatch.setattr(s, "cuelinks_publisher_id", "pub-123")
    monkeypatch.setattr(s, "cuelinks_postback_secret", "s3cret-postback")
    monkeypatch.setattr(s, "cuelinks_postback_auth", "secret")


# --- unit ----------------------------------------------------------------------------------


def test_wrap_and_parse() -> None:
    net = CuelinksNetwork("cuelinks", TEMPLATE, "pub 1", "x")
    wrapped = net.wrap("https://blinkit.com/?a=1&b=2", "REF_123")
    assert wrapped == (
        "https://linksredirect.example/?cid=pub%201&source=linkkit"
        "&url=https%3A%2F%2Fblinkit.com%2F%3Fa%3D1%26b%3D2&subid=REF_123"
    )
    assert CuelinksNetwork("cuelinks", "", "", "").wrap("https://x.in", "r") == "https://x.in"
    c = net.parse_postback(
        {
            "subid": "REF_123",
            "txn_id": "T1",
            "commission": "117.50",
            "sale_amount": "1,234",
            "status": "Confirmed",
        }
    )
    assert c is not None
    assert (c.click_ref, c.transaction_id, c.amount_paise, c.order_amount_paise, c.status) == (
        "REF_123",
        "T1",
        11750,
        123400,
        "approved",
    )
    assert net.parse_postback({"subid": "x"}) is None
    assert rupees_to_paise("₹12.345") == 1235 and rupees_to_paise("") is None
    with pytest.raises(PostbackError):
        rupees_to_paise("-1")
    with pytest.raises(PostbackError):
        net.verify(b"", {"secret": "nope"}, {})
    net.verify(b"", {}, {"x-postback-secret": "x"})
    h = CuelinksNetwork("cuelinks", TEMPLATE, "p", "k", "hmac")
    sig = hmac.new(b"k", b"body", hashlib.sha256).hexdigest()
    h.verify(b"body", {}, {"x-signature": f"sha256={sig}"})
    with pytest.raises(PostbackError):
        h.verify(b"body2", {}, {"x-signature": sig})


# --- click -> postback ---------------------------------------------------------------------


async def _quote(client: AsyncClient, priced: AsyncSession, h: dict[str, str]) -> dict[str, Any]:
    r = await client.post(
        "/v1/compare", json={"items": await _items(priced), "pincode": PIN}, headers=h
    )
    assert r.status_code == 200, r.text
    return dict(r.json())


async def test_click_postback_flow(
    client: AsyncClient, priced: AsyncSession, cuelinks: None
) -> None:
    h = await _auth(client)
    q = await _quote(client, priced, h)
    best = next(o for o in q["options"] if o["rank"] == 1)
    platform = best["platforms"][0]

    # No programme yet: plain link, no network recorded.
    r = (
        await client.post(
            "/v1/affiliate/click",
            json={"quote_option_id": best["option_id"], "platform_id": platform},
            headers=h,
        )
    ).json()
    assert r["url"].startswith("https://") and "linksredirect" not in r["url"]

    # Editors can't change programmes; admins can.
    body = {
        "network": "cuelinks",
        "active": True,
        "payout_notes": "Test programme, Dec 2026",
        "last_checked": "2026-12-20",
    }
    assert (
        await client.put(f"/v1/admin/affiliate/programs/{platform}", json=body, headers=EDITOR)
    ).status_code == 403
    p = await client.put(f"/v1/admin/affiliate/programs/{platform}", json=body, headers=ADMIN)
    assert p.status_code == 200 and p.json()["network_configured"] is True

    r = (
        await client.post(
            "/v1/affiliate/click",
            json={"quote_option_id": best["option_id"], "platform_id": platform},
            headers=h,
        )
    ).json()
    ref = r["click_ref"]
    assert (
        r["url"].startswith("https://linksredirect.example/?cid=pub-123")
        and f"subid={ref}" in r["url"]
    )
    click = await priced.scalar(select(m.AffiliateClick).where(m.AffiliateClick.click_ref == ref))
    assert click is not None and click.network == "cuelinks"

    url = "/v1/affiliate/postback/cuelinks"
    bad = await client.post(url, data={"subid": ref, "txn_id": "TX-1", "commission": "40"})
    assert bad.status_code == 401
    ok = await client.post(
        url + "?secret=s3cret-postback",
        data={
            "subid": ref,
            "txn_id": "TX-1",
            "commission": "40",
            "sale_amount": "520.00",
            "status": "pending",
        },
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["duplicate"] is False and ok.json()["known_click"] is True
    # Same transaction again (status change): no new row.
    again = await client.post(
        url,
        json={"subid": ref, "txn_id": "TX-1", "commission": "40", "status": "approved"},
        headers={"X-Postback-Secret": "s3cret-postback"},
    )
    assert again.json()["duplicate"] is True
    rows = list(
        await priced.scalars(
            select(m.AffiliateConversion).where(m.AffiliateConversion.click_ref == ref)
        )
    )
    assert len(rows) == 1
    await priced.refresh(rows[0])
    assert (rows[0].status, rows[0].amount_paise, rows[0].order_amount_paise) == (
        "approved",
        4000,
        52000,
    )
    assert rows[0].platform_id == PlatformId(platform)
    assert (await client.post("/v1/affiliate/postback/nope?secret=x")).status_code == 404
    missing = await client.post(url + "?secret=s3cret-postback", data={"subid": ref})
    assert missing.status_code == 422

    # CSV import for the same network: one update, one insert, one skipped line.
    csv_body = (
        "sub_id,transaction_id,commission,status\n"
        f"{ref},TX-1,40,paid\n"
        f"{ref},TX-2,25.5,approved\n"
        ",TX-3,10,approved\n"
    )
    imp = await client.post(
        "/v1/admin/affiliate/conversions/import?network=cuelinks",
        content=csv_body,
        headers={**ADMIN, "Content-Type": "text/csv"},
    )
    assert imp.status_code == 200, imp.text
    assert {k: imp.json()[k] for k in ("rows", "inserted", "updated")} == {
        "rows": 3,
        "inserted": 1,
        "updated": 1,
    }
    assert imp.json()["skipped"][0]["line"] == 4

    rep = (await client.get("/v1/admin/affiliate/report", headers=EDITOR)).json()
    row = next(
        r for r in rep["rows"] if r["platform_id"] == platform and r["network"] == "cuelinks"
    )
    assert (row["clicks"], row["conversions"], row["revenue_paise"]) == (1, 2, 4000 + 2550)
    assert rep["totals"]["clicks"] == 2  # the earlier plain click counts under network "none"


# --- sponsored isolation -------------------------------------------------------------------


def _ranked(q: dict[str, Any]) -> list[tuple[Any, ...]]:
    return [
        (
            o["kind"],
            tuple(o["platforms"]),
            o["rank"],
            o["total_min"],
            o["total_expected"],
            o["total_max"],
        )
        for o in q["options"]
    ]


async def test_sponsorships_never_change_ranking(client: AsyncClient, priced: AsyncSession) -> None:
    h = await _auth(client)
    before = await _quote(client, priced, h)
    assert before["affiliate_disclosure"] == AFFILIATE_DISCLOSURE
    assert before["affiliate_disclosure"] == (
        "We may earn a commission if you order via our links. This never changes the ranking."
    )
    assert before["sponsored"] == []

    now = datetime.now(UTC)
    # A substitute in the same category as a cart item, plus a search_top placement.
    butter = await _pid(priced, "Amul", "Butter", 100)
    cat = await priced.scalar(select(m.Product.category).where(m.Product.id == butter))
    in_cart = [i["product_id"] for i in await _items(priced)]
    other = await priced.scalar(
        select(m.Product.id)
        .where(m.Product.category == cat, m.Product.id.not_in(in_cart))
        .order_by(m.Product.id)
        .limit(1)
    )
    assert other is not None
    window = {
        "starts_at": (now - timedelta(hours=1)).isoformat(),
        "ends_at": (now + timedelta(days=7)).isoformat(),
    }
    r = await client.post(
        "/v1/admin/sponsored",
        json={
            "brand": "BrandCo",
            "product_id": str(other),
            "slot": "substitute_suggestion",
            **window,
        },
        headers=ADMIN,
    )
    assert r.status_code == 201, r.text
    clash = await client.post(
        "/v1/admin/sponsored",
        json={
            "brand": "Rival",
            "product_id": str(other),
            "slot": "substitute_suggestion",
            **window,
        },
        headers=ADMIN,
    )
    assert clash.status_code == 409  # max 1 per slot
    unlabelled = await client.post(
        "/v1/admin/sponsored",
        json={
            "brand": "X",
            "product_id": str(other),
            "slot": "search_top",
            "label_text": "Top pick",
            **window,
        },
        headers=ADMIN,
    )
    assert unlabelled.status_code == 422
    salt = await _pid(priced, "Tata", "Salt", 1000)
    st = await client.post(
        "/v1/admin/sponsored",
        json={"brand": "SaltCo", "product_id": salt, "slot": "search_top", **window},
        headers=ADMIN,
    )
    assert st.status_code == 201

    after = await _quote(client, priced, h)
    assert _ranked(after) == _ranked(before)
    assert after["explanation"] == before["explanation"]
    assert len(after["sponsored"]) == 1
    card = after["sponsored"][0]
    assert (
        card["label"] == "Sponsored"
        and card["brand"] == "BrandCo"
        and card["slot"] == "substitute_suggestion"
    )
    assert all("sponsored" not in o for o in after["options"])

    plain = (await client.get("/v1/catalog/search", params={"q": "salt", "pincode": PIN})).json()
    assert [x["id"] for x in plain["results"]][0:1] and len(plain["sponsored"]) == 1
    assert (
        plain["sponsored"][0]["product"]["id"] == salt
        and plain["sponsored"][0]["label"] == "Sponsored"
    )

    # Turning the placements off leaves the ranked results byte-for-byte the same.
    for pid in (r.json()["id"], st.json()["id"]):
        off = await client.patch(
            f"/v1/admin/sponsored/{pid}", json={"active": False}, headers=ADMIN
        )
        assert off.status_code == 200 and off.json()["active"] is False
    unsponsored = (
        await client.get("/v1/catalog/search", params={"q": "salt", "pincode": PIN})
    ).json()
    assert unsponsored["results"] == plain["results"] and unsponsored["sponsored"] == []
    final = await _quote(client, priced, h)
    assert _ranked(final) == _ranked(before) and final["sponsored"] == []
    n = await priced.scalar(
        select(func.count())
        .select_from(m.AuditLog)
        .where(m.AuditLog.entity == "sponsored_placements")
    )
    assert n == 4  # 2 creates + 2 updates


def test_optimiser_module_does_not_know_about_sponsorships() -> None:
    """The ranking code path can't read placements: nothing in it mentions sponsorships."""
    from pathlib import Path

    import app.compare.service as svc
    import asli_core.optimiser as opt

    src = Path(svc.__file__).read_text()
    assert "sponsored." not in src[: src.index("async def run_compare")]
    for f in Path(opt.__file__).parent.glob("*.py"):
        assert "sponsor" not in f.read_text().lower(), f
