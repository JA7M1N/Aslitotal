"""parse_verification: turn a pending verification's redacted OCR blocks into facts."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.accuracy.reputation import apply_events, consensus_prices, get_reputation, price_event
from app.db.models import FeeObservation, PlatformListing, PriceObservation, Verification
from app.location.coverage import record_coverage
from asli_core.accuracy import ReputationEvent
from asli_core.domain import (
    CoverageStatus,
    MatchStatus,
    PlatformId,
    PriceSource,
    VerificationStatus,
)
from asli_core.domain.normalise import norm_title
from asli_core.parsing import ParsedCheckout, TextBlock, detect_platform, parse_checkout
from asli_core.parsing.llm import llm_parse

if TYPE_CHECKING:
    from anthropic import AsyncAnthropic

log = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
PLATFORM_MIN_CONFIDENCE = 0.5
CONTRIB_SOURCE = "contributed"


@dataclass
class ParseReport:
    verification_id: str
    status: str
    platform_id: str | None = None
    consistency_ok: bool = False
    needs_review: bool = False
    method: str = "rules"
    fee_observations: int = 0
    price_observations: int = 0
    listing_ids: list[str] = field(default_factory=list)
    quote_id: str | None = None


def contrib_ref(title: str) -> str:
    """Stable platform_ref for a contributed listing (no platform id is visible on screen)."""
    return "contrib:" + hashlib.sha1(norm_title(title).encode()).hexdigest()[:20]  # noqa: S324


def is_late_night(local: datetime) -> bool:
    return local.hour >= 23 or local.hour < 6


def condition_tags(parsed: ParsedCheckout, local: datetime | None, waived: bool) -> list[str]:
    tags: list[str] = []
    if waived:
        tags.append("waived")
    if local is not None and is_late_night(local):
        tags.append("late_night_window")
    if parsed.membership_hint:
        tags.append(f"membership:{parsed.membership_hint}"[:32])
    return tags


def choose_platform(hint: PlatformId | None, blocks: list[TextBlock]) -> PlatformId | None:
    detected, conf = detect_platform(blocks)
    if detected is not None and conf >= PLATFORM_MIN_CONFIDENCE:
        return detected
    return hint or detected


async def process_verification(
    session: AsyncSession,
    verification_id: str,
    *,
    reputation: float | None = None,
    llm_client: AsyncAnthropic | None = None,
    llm_fallback: bool = False,
) -> ParseReport:
    v = await session.get(Verification, verification_id, with_for_update=True)
    if v is None:
        return ParseReport(verification_id, "missing")
    if v.status != VerificationStatus.PENDING:
        return ParseReport(verification_id, str(v.status), platform_id=v.platform_id)
    blocks = [TextBlock.model_validate(b) for b in (v.raw_blocks or [])]
    platform = choose_platform(v.platform_id, blocks)
    parsed = parse_checkout(blocks, platform)

    if not parsed.consistency_ok and (llm_fallback or llm_client is not None):
        text = "\n".join(b.text for b in blocks)
        alt = await llm_parse(text, client=llm_client) if llm_client else await llm_parse(text)
        if alt is not None and alt.consistency_ok:
            alt.platform_id = alt.platform_id or platform
            parsed = alt

    report = ParseReport(
        verification_id,
        VerificationStatus.PARSED.value,
        platform_id=parsed.platform_id,
        consistency_ok=parsed.consistency_ok,
        needs_review=not parsed.consistency_ok or parsed.platform_id is None,
        method=parsed.method,
        quote_id=str(v.quote_id) if v.quote_id else None,
    )
    v.parsed = parsed.model_dump(mode="json")
    v.platform_id = parsed.platform_id
    v.parse_confidence = parsed.confidence
    v.actual_total_paise = parsed.grand_total_paise
    v.needs_review = report.needs_review
    v.status = VerificationStatus.PARSED

    # Facts are only written for self-consistent parses with a known platform and pincode.
    # Everything else waits in the admin review queue (needs_review).
    if report.needs_review or v.pincode is None or parsed.platform_id is None:
        if v.user_id is not None and not parsed.consistency_ok:
            await apply_events(session, v.user_id, [ReputationEvent.INCONSISTENT])
        await session.flush()
        return report

    if reputation is None:
        reputation = await get_reputation(session, v.user_id)

    platform_id = PlatformId(parsed.platform_id)
    observed_at = v.captured_at or datetime.now(UTC)
    local = observed_at.astimezone(IST)
    for fee in parsed.fees:
        session.add(
            FeeObservation(
                platform_id=platform_id,
                pincode=v.pincode,
                fee_type=fee.fee_type,
                amount_paise=fee.charged_paise,
                cart_subtotal_paise=parsed.item_total_paise,
                observed_local_time=local.strftime("%H:%M"),
                condition_tags=condition_tags(parsed, local, fee.waived),
                verification_id=v.id,
                observed_at=observed_at,
            )
        )
        report.fee_observations += 1

    confidence = round(max(0.0, min(1.0, parsed.confidence * reputation)), 3)
    events: list[ReputationEvent] = []
    for item in parsed.items:
        ref = contrib_ref(item.title)
        await session.execute(
            insert(PlatformListing)
            .values(
                platform_id=platform_id,
                platform_ref=ref,
                platform_title=item.title[:500],
                match_status=MatchStatus.NONE,
            )
            .on_conflict_do_nothing(index_elements=["platform_id", "platform_ref"])
        )
        listing_id = await session.scalar(
            select(PlatformListing.id).where(
                PlatformListing.platform_id == platform_id, PlatformListing.platform_ref == ref
            )
        )
        assert listing_id is not None
        report.listing_ids.append(str(listing_id))
        unit = item.unit_price_paise or item.line_total_paise // max(item.qty, 1)
        others = await consensus_prices(
            session, platform_id, v.pincode, str(listing_id), v.user_id, observed_at
        )
        if (event := price_event(unit, others)) is not None:
            events.append(event)
        session.add(
            PriceObservation(
                listing_id=listing_id,
                pincode=v.pincode,
                price_paise=unit,
                in_stock=True,
                observed_at=observed_at,
                source=PriceSource.CONTRIBUTED,
                source_ref=f"verification:{v.id}",
                confidence=confidence,
                contributor_user_id=v.user_id,
            )
        )
        report.price_observations += 1

    if v.user_id is not None:
        # One verdict per contribution: any outlier price outweighs agreeing ones.
        verdict = (
            [ReputationEvent.OUTLIER]
            if ReputationEvent.OUTLIER in events
            else [ReputationEvent.AGREES]
            if events
            else []
        )
        await apply_events(session, v.user_id, verdict)

    await record_coverage(
        session, platform_id, v.pincode, CoverageStatus.SERVICEABLE, CONTRIB_SOURCE, observed_at
    )
    await session.flush()
    return report
