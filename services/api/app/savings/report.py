"""Savings summaries (app Savings tab) and the monthly push report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import HouseholdMember, NotificationLog, PushToken
from app.db.models import SavingsEntry as EntryRow
from app.savings.households import household_of, member_ids
from app.savings.push import PushMessage, PushSender
from asli_core.savings import MonthTotals, SavingsEntry, month_key, roll_up
from asli_core.savings.ledger import IST

FEE_LABELS = {
    "delivery": "delivery",
    "handling": "handling",
    "small_cart": "small-cart",
    "surge": "surge",
    "rain": "rain",
    "late_night": "late-night",
    "platform": "platform",
    "packaging": "packaging",
}


def _rupees(paise: int) -> str:
    return f"₹{paise // 100:,}" if paise % 100 == 0 else f"₹{paise / 100:,.2f}"


async def totals_for(session: AsyncSession, user_ids: list[str], months: int) -> list[MonthTotals]:
    rows = await session.scalars(select(EntryRow).where(EntryRow.user_id.in_(user_ids)))
    entries = [
        (
            r.month,
            SavingsEntry(r.fees_paid_paise, r.avoidable_fees_paise, r.savings_paise, r.fee_types),
        )
        for r in rows
    ]
    return roll_up(entries)[:months]


async def savings_summary(session: AsyncSession, user_id: str, months: int = 6) -> dict[str, Any]:
    h = await household_of(session, user_id)
    users = await member_ids(session, h.id) if h else [user_id]
    totals = await totals_for(session, users, months)
    return {
        "scope": "household" if h else "user",
        "household": {"id": str(h.id), "name": h.name, "members": len(users)} if h else None,
        "months": [
            {
                "month": t.month,
                "fees_paid_paise": t.fees_paid_paise,
                "avoidable_fees_paise": t.avoidable_fees_paise,
                "savings_paise": t.savings_paise,
                "checkouts": t.checkouts,
                "top_fee_types": [
                    {"fee_type": k, "amount_paise": v} for k, v in t.top_fee_types(3)
                ],
            }
            for t in totals
        ],
        "method_url": "/docs/savings-method",
    }


def report_text(month: str, t: MonthTotals, household: bool) -> tuple[str, str]:
    """Amounts only: no item names, addresses or order ids."""
    title = f"Your {datetime.strptime(month, '%Y-%m').strftime('%B')} savings report"
    who = "Your household" if household else "You"
    body = f"{who} paid {_rupees(t.fees_paid_paise)} in fees"
    if t.avoidable_fees_paise:
        body += f" ({_rupees(t.avoidable_fees_paise)} avoidable)"
    body += f" and saved {_rupees(t.savings_paise)} across {t.checkouts} orders."
    top = t.top_fee_types(1)
    if top:
        body += f" Biggest fee: {FEE_LABELS.get(top[0][0], top[0][0])}."
    return title, body


@dataclass
class MonthlyReport:
    month: str
    groups: int = 0
    pushed_users: list[str] = field(default_factory=list)


async def monthly_report(
    session: AsyncSession, sender: PushSender, now: datetime | None = None
) -> MonthlyReport:
    """Run on the 1st at 09:00 IST: last month's summary per household (or single user)."""
    now = now or datetime.now(UTC)
    first_of_month = now.astimezone(IST).replace(day=1, hour=12)
    month = month_key(first_of_month - timedelta(days=1))
    report = MonthlyReport(month)
    users = {
        str(u)
        for u in await session.scalars(
            select(EntryRow.user_id).where(EntryRow.month == month).distinct()
        )
    }
    members = dict(
        (str(u), str(h))
        for u, h in await session.execute(
            select(HouseholdMember.user_id, HouseholdMember.household_id)
        )
    )
    # One report per household (all its members), or per user outside any household.
    groups: dict[str, list[str]] = {}
    for u in sorted(users):
        h = members.get(u)
        if h is None:
            groups[f"user:{u}"] = [u]
        else:
            groups[h] = sorted(m for m, mh in members.items() if mh == h)
    for key, group_users in groups.items():
        totals = [t for t in await totals_for(session, group_users, 24) if t.month == month]
        if not totals:
            continue
        report.groups += 1
        title, body = report_text(month, totals[0], not key.startswith("user:"))
        for u in group_users:
            logged = await session.execute(
                insert(NotificationLog)
                .values(user_id=u, kind="monthly_report", ref=month)
                .on_conflict_do_nothing(index_elements=["user_id", "kind", "ref"])
                .returning(NotificationLog.id)
            )
            if logged.scalar() is None:
                continue  # already sent this month
            tokens = list(
                await session.scalars(select(PushToken.token).where(PushToken.user_id == u))
            )
            await sender.send(
                [
                    PushMessage(t, title, body, {"type": "monthly_report", "month": month})
                    for t in tokens
                ]
            )
            report.pushed_users.append(u)
    await session.flush()
    return report
