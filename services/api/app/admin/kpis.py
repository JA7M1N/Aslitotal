"""Blueprint KPIs (section 15), computed from our own tables. Synthetic users are excluded."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AffiliateClick, Quote, SavingsEntry, User, Verification
from asli_core.accuracy import WITHIN_PAISE
from asli_core.domain import VerificationStatus


def _ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def _real_users() -> Any:
    return and_(User.auth_provider != "synthetic", User.deleted_at.is_(None))


async def _count(session: AsyncSession, q: Select[Any]) -> int:
    return int(await session.scalar(q) or 0)


async def compute_kpis(session: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    d30, d7 = now - timedelta(days=30), now - timedelta(days=7)

    # Activation: new users with a compare or an X-ray (verification) within 24 h.
    new_users = select(User.id, User.created_at).where(_real_users(), User.created_at >= d30)
    nu = new_users.subquery()
    activated = select(func.count(func.distinct(nu.c.id))).where(
        (
            select(Quote.id)
            .where(
                Quote.user_id == nu.c.id, Quote.created_at <= nu.c.created_at + timedelta(days=1)
            )
            .exists()
        )
        | (
            select(Verification.id)
            .where(
                Verification.user_id == nu.c.id,
                Verification.created_at <= nu.c.created_at + timedelta(days=1),
            )
            .exists()
        )
    )
    n_new = await _count(session, select(func.count()).select_from(nu))
    n_activated = await _count(session, activated)

    # Weekly comparisons (compare + X-ray) per weekly active user.
    q7 = await _count(session, select(func.count(Quote.id)).where(Quote.created_at >= d7))
    v7 = await _count(
        session, select(func.count(Verification.id)).where(Verification.created_at >= d7)
    )
    wau = await _count(
        session,
        select(func.count(func.distinct(Quote.user_id))).where(Quote.created_at >= d7),
    )

    # Verification rate: click-outs followed by a screenshot from the same user within 24 h.
    clicks = await _count(
        session, select(func.count(AffiliateClick.id)).where(AffiliateClick.ts >= d30)
    )
    verified_clicks = await _count(
        session,
        select(func.count(AffiliateClick.id)).where(
            AffiliateClick.ts >= d30,
            select(Verification.id)
            .where(
                Verification.user_id == AffiliateClick.user_id,
                Verification.created_at >= AffiliateClick.ts,
                Verification.created_at <= AffiliateClick.ts + timedelta(days=1),
            )
            .exists(),
        ),
    )

    # Quote accuracy: matched verifications within ₹10.
    matched = select(Verification.error_paise).where(
        Verification.status == VerificationStatus.MATCHED,
        Verification.error_paise.is_not(None),
        Verification.created_at >= d30,
    )
    errors = [int(e) for e in await session.scalars(matched) if e is not None]
    within = sum(1 for e in errors if abs(e) <= WITHIN_PAISE)

    # Median verified saving (orders with a usual-app baseline).
    savings = sorted(
        int(s)
        for s in await session.scalars(
            select(SavingsEntry.savings_paise).where(
                SavingsEntry.baseline_expected_paise.is_not(None), SavingsEntry.created_at >= d30
            )
        )
    )
    median_saving = savings[len(savings) // 2] if savings else None

    # D30: users who signed up 30-60 days ago and were active on days 28-35 after signup.
    cohort = (
        select(User.id, User.created_at)
        .where(_real_users(), User.created_at < now - timedelta(days=30))
        .where(User.created_at >= now - timedelta(days=60))
        .subquery()
    )
    retained = select(func.count(func.distinct(cohort.c.id))).where(
        select(Quote.id)
        .where(
            Quote.user_id == cohort.c.id,
            Quote.created_at >= cohort.c.created_at + timedelta(days=28),
            Quote.created_at < cohort.c.created_at + timedelta(days=36),
        )
        .exists()
    )
    n_cohort = await _count(session, select(func.count()).select_from(cohort))
    n_retained = await _count(session, retained)

    quotes30 = await _count(session, select(func.count(Quote.id)).where(Quote.created_at >= d30))
    return {
        "computed_at": now.isoformat(),
        "window_days": 30,
        "activation": {"value": _ratio(n_activated, n_new), "n": n_new, "target": 0.4},
        "weekly_comparisons_per_wau": {
            "value": round((q7 + v7) / wau, 2) if wau else None,
            "n": wau,
            "target": 2.0,
        },
        "verification_rate": {
            "value": _ratio(verified_clicks, clicks),
            "n": clicks,
            "target": 0.15,
        },
        "quote_accuracy": {"value": _ratio(within, len(errors)), "n": len(errors), "target": 0.8},
        "median_verified_saving_paise": {
            "value": median_saving,
            "n": len(savings),
            "target": 2000,
        },
        "d30_retention": {"value": _ratio(n_retained, n_cohort), "n": n_cohort, "target": 0.15},
        "affiliate_ctr": {"value": _ratio(clicks, quotes30), "n": quotes30, "target": None},
    }
