"""Build the Fee X-ray for a parsed verification."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compare.service import price_elsewhere
from app.db.models import Pincode, PlatformListing, Verification
from app.errors import ApiError
from app.fees.store import get_active_rule_set
from app.ingest.process import contrib_ref
from app.matching.service import candidates_for
from app.routers.me import user_memberships
from asli_core.domain import MatchStatus, PlatformId, VerificationStatus
from asli_core.matching import match
from asli_core.matching.types import ListingIn
from asli_core.optimiser import CompareContext
from asli_core.parsing.models import ParsedCheckout
from asli_core.xray import xray

IST = ZoneInfo("Asia/Kolkata")
USABLE = (MatchStatus.AUTO, MatchStatus.CONFIRMED)


async def match_items(
    session: AsyncSession, platform: str | None, titles: list[str]
) -> dict[str, str | None]:
    """Parsed item title -> product id (contributed listing match first, then on the fly)."""
    out: dict[str, str | None] = {}
    for title in titles:
        pid = None
        if platform:
            pid = await session.scalar(
                select(PlatformListing.product_id).where(
                    PlatformListing.platform_id == PlatformId(platform),
                    PlatformListing.platform_ref == contrib_ref(title),
                    PlatformListing.match_status.in_(USABLE),
                )
            )
        if pid is None:
            listing = ListingIn(title, platform, None)
            res = match(listing, await candidates_for(session, listing))
            pid = res.product_id if res.status == "auto" else None
        out[title] = str(pid) if pid else None
    return out


async def build_xray(
    session: AsyncSession, redis: Redis | None, user_id: str, verification_id: str
) -> dict[str, Any]:
    v = await session.scalar(
        select(Verification).where(
            Verification.id == verification_id, Verification.user_id == user_id
        )
    )
    if v is None:
        raise ApiError(404, "not_found", "verification not found")
    base: dict[str, Any] = {
        "verification_id": str(v.id),
        "status": v.status.value,
        "platform_id": v.platform_id.value if v.platform_id else None,
        "parsed": None,
        "consistency_ok": False,
        "fees_paid_paise": 0,
        "item_total_paise": None,
        "fee_pct_of_cart": None,
        "fee_explanations": [],
        "avoidable_total_paise": 0,
        "alternatives": [],
        "matched_items": 0,
        "unmatched_items": 0,
    }
    if v.status == VerificationStatus.PENDING or v.parsed is None:
        return base

    parsed = ParsedCheckout.model_validate(v.parsed)
    platform = v.platform_id.value if v.platform_id else parsed.platform_id
    pin = await session.get(Pincode, v.pincode) if v.pincode else None
    rules = None
    at = v.captured_at or datetime.now(UTC)
    if platform and pin is not None:
        rs = await get_active_rule_set(
            session, PlatformId(platform), pin.pincode, pin.city, at, redis
        )
        rules = rs.config if rs else None
    x = xray(parsed, rules)

    alternatives: list[dict[str, Any]] = []
    matched: dict[str, str | None] = {}
    if pin is not None and parsed.items:
        matched = await match_items(session, platform, [i.title for i in parsed.items])
        qty: dict[str, int] = {}
        for item in parsed.items:
            pid = matched.get(item.title)
            if pid:
                qty[pid] = qty.get(pid, 0) + item.qty
        ctx = CompareContext(
            pincode=pin.pincode,
            city=pin.city,
            local_time=at.astimezone(IST).time().replace(second=0, microsecond=0),
            at=datetime.now(UTC),
            memberships=await user_memberships(session, user_id),
        )
        unmatched = sum(1 for p in matched.values() if p is None)
        options = await price_elsewhere(
            session, redis, pin, list(qty.items()), ctx, frozenset({platform} if platform else ())
        )
        for o in options:
            if o["excluded_reason"] == "not_available":
                continue
            alternatives.append(
                {
                    "platform_id": o["platforms"][0],
                    "total_min": o["total_min"],
                    "total_expected": o["total_expected"],
                    "total_max": o["total_max"],
                    "confidence": o["confidence"],
                    "missing_count": len(o["missing"]) + unmatched,
                    "excluded_reason": o["excluded_reason"],
                }
            )
        alternatives.sort(
            key=lambda a: (a["excluded_reason"] is not None, a["total_expected"], a["platform_id"])
        )

    return {
        **base,
        "platform_id": platform,
        "parsed": v.parsed,
        "consistency_ok": parsed.consistency_ok,
        "fees_paid_paise": x.fees_paid_paise,
        "item_total_paise": x.item_total_paise,
        "fee_pct_of_cart": x.fee_pct_of_cart,
        "fee_explanations": [asdict(e) for e in x.explanations],
        "avoidable_total_paise": x.avoidable_total_paise,
        "alternatives": alternatives,
        "matched_items": sum(1 for p in matched.values() if p),
        "unmatched_items": sum(1 for p in matched.values() if p is None),
    }
