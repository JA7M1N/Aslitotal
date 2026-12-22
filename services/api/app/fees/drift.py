"""detect_fee_drift: compare recent fee observations with engine predictions."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FeeDriftAlert, FeeObservation, FeeRuleSet, Pincode
from app.fees.store import to_rule_set
from asli_core.domain import FeeRuleStatus, PlatformId
from asli_core.fees import FeeContext, NoRuleSet, compute_fees, select_rule_set

WINDOW_DAYS = 7
OUTSIDE_SHARE = 0.30
MIN_SAMPLES = 5
MAX_EXAMPLES = 10


@dataclass
class DriftReport:
    checked: int = 0
    groups: int = 0
    alerts: list[tuple[str, str, str]] = field(default_factory=list)


def _local(hhmm: str | None, observed_at: datetime) -> time:
    if hhmm:
        h, m = hhmm.split(":")
        return time(int(h), int(m))
    return (observed_at + timedelta(hours=5, minutes=30)).time()


async def detect_fee_drift(
    session: AsyncSession, *, now: datetime | None = None, min_samples: int = MIN_SAMPLES
) -> DriftReport:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=WINDOW_DAYS)
    rows = (
        await session.execute(
            select(FeeObservation, Pincode.city)
            .join(Pincode, Pincode.pincode == FeeObservation.pincode)
            .where(FeeObservation.observed_at >= since, FeeObservation.observed_at <= now)
        )
    ).all()
    # Retired sets still count for observations made while they were in force.
    sets = [
        to_rule_set(r).model_copy(update={"status": "active"})
        for r in (
            await session.scalars(
                select(FeeRuleSet).where(
                    FeeRuleSet.status.in_([FeeRuleStatus.ACTIVE, FeeRuleStatus.RETIRED])
                )
            )
        ).all()
    ]
    report = DriftReport()
    groups: dict[tuple[str, str, str], list[tuple[str, bool]]] = defaultdict(list)
    versions: dict[tuple[str, str, str], str] = {}
    for obs, city in rows:
        ctx = FeeContext(
            platform_id=PlatformId(obs.platform_id),
            pincode=obs.pincode,
            city=city,
            local_time=_local(obs.observed_local_time, obs.observed_at),
            conditions_unknown=True,
        )
        try:
            rs = select_rule_set(sets, ctx, obs.observed_at)
        except NoRuleSet:
            continue
        res = compute_fees(rs, obs.cart_subtotal_paise or 0, ctx)
        lo = sum(line.min for line in res.lines if line.category == obs.fee_type)
        hi = sum(line.max for line in res.lines if line.category == obs.fee_type)
        inside = lo <= obs.amount_paise <= hi
        key = (obs.platform_id.value, city, obs.fee_type)
        groups[key].append((str(obs.id), inside))
        versions[key] = rs.version
        report.checked += 1

    report.groups = len(groups)
    for (platform, city, fee_type), samples in groups.items():
        outside = [oid for oid, ok in samples if not ok]
        if len(samples) < min_samples or len(outside) / len(samples) <= OUTSIDE_SHARE:
            continue
        open_alert = await session.scalar(
            select(FeeDriftAlert).where(
                FeeDriftAlert.platform_id == PlatformId(platform),
                FeeDriftAlert.city == city,
                FeeDriftAlert.fee_type == fee_type,
                FeeDriftAlert.resolved_at.is_(None),
            )
        )
        if open_alert is not None:
            open_alert.sample_count = len(samples)
            open_alert.outside_count = len(outside)
            open_alert.example_ids = outside[:MAX_EXAMPLES]
            continue
        session.add(
            FeeDriftAlert(
                platform_id=PlatformId(platform),
                city=city,
                fee_type=fee_type,
                sample_count=len(samples),
                outside_count=len(outside),
                example_ids=outside[:MAX_EXAMPLES],
                rule_set_version=versions[(platform, city, fee_type)],
            )
        )
        report.alerts.append((platform, city, fee_type))
    await session.flush()
    return report
