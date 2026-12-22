"""match_verification_to_quote: check a checkout against the quote the user acted on."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import QuoteOption, Verification
from app.xray.service import match_items
from asli_core.accuracy import QuotedLine, item_overlap, quote_error
from asli_core.accuracy.errors import MIN_OVERLAP
from asli_core.domain import QuoteOptionKind, VerificationStatus
from asli_core.parsing.models import ParsedCheckout

LINKED = "linked"
UNLINKED = "unlinked"


@dataclass
class MatchReport:
    verification_id: str
    result: str  # linked | unlinked | skipped
    reason: str | None = None
    option_id: str | None = None
    overlap: float | None = None
    error_paise: int | None = None


def _quoted_lines(option: QuoteOption, platform: str) -> list[QuotedLine]:
    lines = option.detail.get("lines") or []
    return [
        QuotedLine(str(ln["product_id"]), int(ln["qty"]), int(ln["unit_price_paise"]))
        for ln in lines
        if ln.get("platform_id") == platform
    ]


async def _option_for(session: AsyncSession, quote_id: str, platform: str) -> QuoteOption | None:
    """The single-app option for that platform; failing that, a split that includes it."""
    options = list(
        await session.scalars(select(QuoteOption).where(QuoteOption.quote_id == quote_id))
    )
    single = [o for o in options if o.kind == QuoteOptionKind.SINGLE and o.platforms == [platform]]
    if single:
        return single[0]
    return next((o for o in options if platform in o.platforms), None)


def _expected_for(option: QuoteOption, platform: str) -> int:
    """Expected total for one platform's basket. For a split, that side's total."""
    if option.platforms == [platform]:
        return int(option.total_expected)
    items = sum(
        int(ln["line_total_paise"])
        for ln in option.detail.get("lines") or []
        if ln.get("platform_id") == platform
    )
    fees = sum(
        int(f["expected"])
        for f in option.detail.get("fee_lines") or []
        if f.get("platform_id") == platform
    )
    return items + fees


async def match_verification_to_quote(session: AsyncSession, verification_id: str) -> MatchReport:
    v = await session.get(Verification, verification_id, with_for_update=True)
    if v is None:
        return MatchReport(verification_id, "skipped", "missing")
    if v.quote_id is None or v.status != VerificationStatus.PARSED or v.parsed is None:
        return MatchReport(verification_id, "skipped", "not_parsed_or_no_quote")
    parsed = ParsedCheckout.model_validate(v.parsed)

    def unlinked(reason: str, overlap: float | None = None) -> MatchReport:
        v.quote_link = UNLINKED
        v.item_overlap = overlap
        return MatchReport(verification_id, UNLINKED, reason, overlap=overlap)

    if not parsed.consistency_ok or parsed.grand_total_paise is None or v.platform_id is None:
        return unlinked("unreliable_parse")
    platform = v.platform_id.value
    option = await _option_for(session, str(v.quote_id), platform)
    if option is None:
        return unlinked("platform_mismatch")

    quoted = _quoted_lines(option, platform)
    matched = await match_items(session, platform, [i.title for i in parsed.items])
    actual: Counter[str] = Counter()
    extra = 0
    for item in parsed.items:
        pid = matched.get(item.title)
        if pid is None:
            extra += item.line_total_paise
        else:
            actual[pid] += item.qty
    quoted_qty = {ln.product_id: ln.qty for ln in quoted}
    overlap = round(item_overlap(quoted_qty, actual), 4)
    if overlap < MIN_OVERLAP:
        return unlinked("low_item_overlap", overlap)

    # Products bought but not quoted are added at their bill price.
    extra += sum(
        it.line_total_paise
        for it in parsed.items
        if (pid := matched.get(it.title)) is not None and pid not in quoted_qty
    )
    err = quote_error(
        parsed.grand_total_paise, _expected_for(option, platform), quoted, actual, extra
    )
    v.quote_option_id = option.id
    v.quote_link = LINKED
    v.item_overlap = overlap
    v.actual_total_paise = parsed.grand_total_paise
    v.error_paise = err
    v.status = VerificationStatus.MATCHED
    await session.flush()
    return MatchReport(verification_id, LINKED, None, str(option.id), overlap, err)
