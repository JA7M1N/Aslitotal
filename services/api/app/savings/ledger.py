"""update_savings: one savings entry per parsed checkout, re-summed into savings_ledger."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import HouseholdMember, SavingsLedger, Verification
from app.db.models import SavingsEntry as EntryRow
from app.xray.service import build_xray
from asli_core.domain import VerificationStatus
from asli_core.parsing.models import ParsedCheckout
from asli_core.savings import month_key, most_used_platform, savings_entry

BASELINE_DAYS = 90


@dataclass
class SavingsReport:
    verification_id: str
    result: str  # recorded | skipped
    reason: str | None = None
    month: str | None = None
    savings_paise: int = 0


async def usual_platform(session: AsyncSession, user_id: str, until: datetime) -> str | None:
    rows = await session.scalars(
        select(Verification.platform_id)
        .where(
            Verification.user_id == user_id,
            Verification.platform_id.is_not(None),
            Verification.status.in_([VerificationStatus.PARSED, VerificationStatus.MATCHED]),
            func.coalesce(Verification.captured_at, Verification.created_at)
            >= until - timedelta(days=BASELINE_DAYS),
        )
        .order_by(func.coalesce(Verification.captured_at, Verification.created_at), Verification.id)
    )
    return most_used_platform([p.value for p in rows if p is not None])


async def resum_ledger(session: AsyncSession, user_id: str, month: str) -> None:
    totals = (
        await session.execute(
            select(
                func.coalesce(func.sum(EntryRow.fees_paid_paise), 0),
                func.coalesce(func.sum(EntryRow.avoidable_fees_paise), 0),
                func.coalesce(func.sum(EntryRow.savings_paise), 0),
            ).where(EntryRow.user_id == user_id, EntryRow.month == month)
        )
    ).one()
    household = await session.scalar(
        select(HouseholdMember.household_id).where(HouseholdMember.user_id == user_id)
    )
    values = {
        "household_id": household,
        "fees_paid_paise": int(totals[0]),
        "avoidable_fees_paise": int(totals[1]),
        "savings_paise": int(totals[2]),
    }
    await session.execute(
        insert(SavingsLedger)
        .values(user_id=user_id, month=month, **values)
        .on_conflict_do_update(index_elements=["user_id", "month"], set_=values)
    )


async def update_savings(
    session: AsyncSession, redis: Redis | None, verification_id: str
) -> SavingsReport:
    v = await session.get(Verification, verification_id)
    if v is None or v.user_id is None:
        return SavingsReport(verification_id, "skipped", "missing")
    if v.status not in (VerificationStatus.PARSED, VerificationStatus.MATCHED) or not v.parsed:
        return SavingsReport(verification_id, "skipped", "not_parsed")
    parsed = ParsedCheckout.model_validate(v.parsed)
    if not parsed.consistency_ok or parsed.grand_total_paise is None or v.platform_id is None:
        return SavingsReport(verification_id, "skipped", "unreliable_parse")

    at = v.captured_at or v.created_at or datetime.now(UTC)
    x = await build_xray(session, redis, str(v.user_id), verification_id)
    usual = await usual_platform(session, str(v.user_id), at)
    baseline: int | None = None
    # Savings only against a different usual app, and only when every item was matched.
    if usual and usual != v.platform_id.value and x["unmatched_items"] == 0:
        alt = next(
            (
                a
                for a in x["alternatives"]
                if a["platform_id"] == usual and not a.get("excluded_reason")
            ),
            None,
        )
        baseline = alt["total_expected"] if alt and alt["missing_count"] == 0 else None

    e = savings_entry(
        ((f.fee_type, f.amount_paise, f.waived) for f in parsed.fees),
        int(x["avoidable_total_paise"]),
        parsed.grand_total_paise,
        baseline,
    )
    month = month_key(at)
    values = {
        "user_id": v.user_id,
        "month": month,
        "platform_id": v.platform_id,
        "fees_paid_paise": e.fees_paid_paise,
        "avoidable_fees_paise": e.avoidable_fees_paise,
        "savings_paise": e.savings_paise,
        "fee_types": e.fee_types,
        "baseline_platform": usual if baseline is not None else None,
        "baseline_expected_paise": baseline,
        "actual_total_paise": parsed.grand_total_paise,
    }
    await session.execute(
        insert(EntryRow)
        .values(verification_id=v.id, **values)
        .on_conflict_do_update(index_elements=["verification_id"], set_=values)
    )
    await resum_ledger(session, str(v.user_id), month)
    await session.flush()
    return SavingsReport(verification_id, "recorded", None, month, e.savings_paise)
