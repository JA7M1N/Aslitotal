"""Optional LLM fallback for checkout parsing (env flag PARSER_LLM_FALLBACK=1).

Only **redacted** OCR text is sent. The model's answer is constrained to a JSON schema and
validated with Pydantic before it is used; the arithmetic consistency check is re-run locally,
so the LLM can never mark its own output as consistent.
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Any, get_args

from pydantic import BaseModel, Field

from asli_core.domain import PLATFORM_IDS
from asli_core.parsing.checkout import TOLERANCE_PAISE
from asli_core.parsing.models import (
    FeeType,
    ParsedCheckout,
    ParsedDiscount,
    ParsedFee,
    ParsedItem,
)

if TYPE_CHECKING:
    from anthropic import AsyncAnthropic

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
_FEE_TYPES: tuple[str, ...] = get_args(FeeType)

SYSTEM_PROMPT = (
    "You extract structured data from OCR text of an Indian quick-commerce cart, checkout "
    "or bill screen. Personal details have already been masked. Report only what the text "
    "shows; never invent items or amounts. All money is in paise (Rs 1 = 100 paise). "
    "A fee shown as FREE or struck through and replaced by 0 is waived: give its original "
    "amount if visible (else 0) and set waived=true. Discounts are positive numbers. "
    f"fee_type must be one of: {', '.join(_FEE_TYPES)}. platform_id must be one of: "
    f"{', '.join(PLATFORM_IDS)}, or null if unclear."
)


class LLMItem(BaseModel):
    title: str
    qty: int = Field(ge=1)
    line_total_paise: int = Field(ge=0)


class LLMFee(BaseModel):
    fee_type: str
    label_raw: str
    amount_paise: int = Field(ge=0)
    waived: bool


class LLMDiscount(BaseModel):
    label_raw: str
    amount_paise: int = Field(ge=0)


class LLMCheckout(BaseModel):
    platform_id: str | None
    items: list[LLMItem]
    item_total_paise: int | None
    fees: list[LLMFee]
    discounts: list[LLMDiscount]
    grand_total_paise: int | None
    membership_hint: str | None


def llm_enabled() -> bool:
    return os.environ.get("PARSER_LLM_FALLBACK", "0") == "1"


def to_parsed(raw: LLMCheckout) -> ParsedCheckout:
    """Convert validated LLM output to ParsedCheckout and re-check the arithmetic locally."""
    platform = raw.platform_id if raw.platform_id in PLATFORM_IDS else None
    fees = [
        ParsedFee(
            fee_type=f.fee_type if f.fee_type in _FEE_TYPES else "other",
            label_raw=f.label_raw,
            amount_paise=f.amount_paise,
            waived=f.waived,
        )
        for f in raw.fees
    ]
    out = ParsedCheckout(
        platform_id=platform,
        items=[
            ParsedItem(
                title=i.title,
                qty=i.qty,
                unit_price_paise=i.line_total_paise // i.qty if i.qty else None,
                line_total_paise=i.line_total_paise,
            )
            for i in raw.items
        ],
        item_total_paise=raw.item_total_paise,
        fees=fees,
        discounts=[
            ParsedDiscount(label_raw=d.label_raw, amount_paise=d.amount_paise)
            for d in raw.discounts
        ],
        grand_total_paise=raw.grand_total_paise,
        membership_hint=raw.membership_hint,
        method="llm",
    )
    if out.item_total_paise is None and out.items:
        out.item_total_paise = sum(i.line_total_paise for i in out.items)
    if out.item_total_paise is not None and out.grand_total_paise is not None:
        expected = (
            out.item_total_paise
            + out.fees_charged_paise
            - sum(d.amount_paise for d in out.discounts)
        )
        out.consistency_ok = abs(expected - out.grand_total_paise) <= TOLERANCE_PAISE
    # LLM output is capped below rules-based confidence.
    out.confidence = 0.75 if out.consistency_ok else 0.3
    return out


async def llm_parse(
    redacted_text: str,
    *,
    client: AsyncAnthropic | None = None,
    model: str | None = None,
) -> ParsedCheckout | None:
    """Ask the LLM to parse redacted text. Returns None when disabled, refused or invalid."""
    if client is None:
        if not llm_enabled():
            return None
        from anthropic import AsyncAnthropic

        client = AsyncAnthropic()
    try:
        resp: Any = await client.messages.parse(
            model=model or os.environ.get("PARSER_LLM_MODEL", DEFAULT_MODEL),
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": redacted_text}],
            output_format=LLMCheckout,
        )
    except Exception:  # network, auth, validation: fallback must never break ingestion
        log.warning("LLM checkout fallback failed", exc_info=True)
        return None
    if getattr(resp, "stop_reason", None) == "refusal" or resp.parsed_output is None:
        return None
    parsed: LLMCheckout = resp.parsed_output
    return to_parsed(parsed)
