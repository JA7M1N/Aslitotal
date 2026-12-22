"""Prompt 13: GET /v1/xray/{id} and POST /v1/ingest/shared-text."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models as m
from app.ingest.process import process_verification
from app.matching.service import rebuild_embeddings
from asli_core.matching.embed import HashingEncoder
from tests.support import PIN, FakeQueue, make_client
from tests.test_compare import _auth

ZEPTO = """Zepto
Cart
2 x Amul Taaza Toned Milk 500 ml  ₹56
Tata Salt 1 kg  ₹28
Lay's Classic Salted Chips  ₹92
Item Total ₹176
Delivery Fee ₹30
Late Night Fee ₹35
Handling Fee ₹0
To Pay ₹241"""


@pytest.fixture
async def xclient(priced: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    await rebuild_embeddings(priced, HashingEncoder())
    async for c in make_client(priced, queue):
        yield c


async def _submit(c: AsyncClient, h: dict[str, str], text: str, **kw: Any) -> str:
    r = await c.post(
        "/v1/consents",
        json={"purpose": "contribute_prices", "version": "2026-12", "granted": True},
        headers=h,
    )
    assert r.status_code == 201
    blocks = [{"text": t, "bbox": [0, i * 20, 300, 16]} for i, t in enumerate(text.splitlines())]
    r = await c.post(
        "/v1/ingest/screenshot-text",
        json={
            "captured_at": kw.get("captured_at", datetime.now(UTC).isoformat()),
            "pincode": PIN,
            "blocks": blocks,
            "platform_hint": kw.get("platform_hint"),
        },
        headers=h,
    )
    assert r.status_code == 202, r.text
    return str(r.json()["verification_id"])


async def test_xray_pending_then_parsed(xclient: AsyncClient, priced: AsyncSession) -> None:
    h = await _auth(xclient)
    vid = await _submit(xclient, h, ZEPTO, platform_hint="zepto")
    r = await xclient.get(f"/v1/xray/{vid}", headers=h)
    assert r.status_code == 200
    assert r.json()["status"] == "pending" and r.json()["fee_explanations"] == []

    await process_verification(priced, vid)
    x = (await xclient.get(f"/v1/xray/{vid}", headers=h)).json()
    assert x["status"] == "parsed" and x["platform_id"] == "zepto" and x["consistency_ok"]
    assert x["fees_paid_paise"] == 6500 and x["item_total_paise"] == 17600
    assert x["fee_pct_of_cart"] == 36.9
    by = {e["fee_type"]: e for e in x["fee_explanations"]}
    assert set(by) == {"delivery", "late_night"}  # ₹0 handling is not a fee paid
    assert by["delivery"]["avoidable"] and by["delivery"]["how_to_avoid"] == (
        "Add ₹23 to remove the delivery fee."
    )
    assert by["late_night"]["avoidable"]
    assert x["avoidable_total_paise"] == 6500

    alts = x["alternatives"]
    assert alts and all(a["platform_id"] != "zepto" for a in alts)
    assert x["matched_items"] >= 2
    assert all(a["missing_count"] >= x["unmatched_items"] for a in alts)
    ranked = [a for a in alts if a["excluded_reason"] is None]
    assert [a["total_expected"] for a in ranked] == sorted(a["total_expected"] for a in ranked)

    other = await _auth(xclient, "another-device-00000077")
    assert (await xclient.get(f"/v1/xray/{vid}", headers=other)).status_code == 404


async def test_shared_text_matches_catalogue(xclient: AsyncClient, priced: AsyncSession) -> None:
    h = await _auth(xclient)
    r = await xclient.post(
        "/v1/ingest/shared-text",
        json={
            "text": "Check out Amul Taaza Toned Milk 500 ml on Zepto for ₹29 "
            "https://www.zeptonow.com/pn/amul/pvid/1",
            "pincode": PIN,
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["title"] == "Amul Taaza Toned Milk 500 ml"
    assert out["price_paise"] == 2900 and out["platform_id"] == "zepto"
    product = await priced.get(m.Product, out["product_id"])
    assert product is not None and product.brand == "Amul" and product.net_qty == 500
    assert out["match_status"] == "auto"
    assert any(c["product_id"] == out["product_id"] for c in out["candidates"])

    bad = await xclient.post(
        "/v1/ingest/shared-text", json={"text": "https://blinkit.com/x"}, headers=h
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "no_product_text"
