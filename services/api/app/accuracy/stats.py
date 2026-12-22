"""compute_accuracy_stats: rolling 30-day accuracy per platform x cluster x IST time band."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AccuracyStat, AdminAlert, Pincode, Verification
from asli_core.accuracy import bias_alert, summarise, time_band
from asli_core.domain import PlatformId, VerificationStatus

IST = ZoneInfo("Asia/Kolkata")
WINDOW_DAYS = 30
BIAS_ALERT_KIND = "quote_bias"

Cell = tuple[PlatformId, str, str]  # platform, cluster, band


@dataclass
class StatsReport:
    cells: int = 0
    verifications: int = 0
    removed: int = 0
    alerts_opened: list[str] = field(default_factory=list)
    alerts_resolved: int = 0


async def compute_accuracy_stats(
    session: AsyncSession, now: datetime | None = None, window_days: int = WINDOW_DAYS
) -> StatsReport:
    now = now or datetime.now(UTC)
    observed = func.coalesce(Verification.captured_at, Verification.created_at)
    rows: Any = await session.execute(
        select(Verification.platform_id, Pincode.cluster_id, observed, Verification.error_paise)
        .join(Pincode, Pincode.pincode == Verification.pincode)
        .where(
            Verification.status == VerificationStatus.MATCHED,
            Verification.error_paise.is_not(None),
            Verification.platform_id.is_not(None),
            Pincode.cluster_id.is_not(None),
            observed >= now - timedelta(days=window_days),
            observed <= now,
        )
    )
    groups: dict[Cell, list[int]] = defaultdict(list)
    report = StatsReport()
    for platform, cluster, at, err in rows:
        band: str = time_band(at.astimezone(IST).time())
        groups[(platform, cluster, band)].append(int(err))
        report.verifications += 1

    for (platform, cluster, cell_band), errors in groups.items():
        band = cell_band
        s = summarise(errors)
        values = {
            "n": s.n,
            "pct_within_1000": s.pct_within_1000,
            "mae_paise": s.mae_paise,
            "bias_paise": s.bias_paise,
            "computed_at": now,
        }
        await session.execute(
            insert(AccuracyStat)
            .values(
                platform_id=platform,
                pincode_cluster=cluster,
                time_band=band,
                window_days=window_days,
                **values,
            )
            .on_conflict_do_update(
                index_elements=["platform_id", "pincode_cluster", "time_band", "window_days"],
                set_=values,
            )
        )
        scope = f"{cluster}:{band}"
        if bias_alert(s):
            opened = await session.execute(
                insert(AdminAlert)
                .values(
                    kind=BIAS_ALERT_KIND,
                    platform_id=platform,
                    scope=scope,
                    payload={"n": s.n, "bias_paise": s.bias_paise, "mae_paise": s.mae_paise},
                )
                .on_conflict_do_nothing(
                    index_elements=["kind", "platform_id", "scope"],
                    index_where=text("resolved_at IS NULL"),
                )
                .returning(AdminAlert.id)
            )
            if opened.scalar() is not None:
                report.alerts_opened.append(f"{platform.value}:{scope}")
        else:
            res = await session.execute(
                update(AdminAlert)
                .where(
                    AdminAlert.kind == BIAS_ALERT_KIND,
                    AdminAlert.platform_id == platform,
                    AdminAlert.scope == scope,
                    AdminAlert.resolved_at.is_(None),
                )
                .values(resolved_at=now)
            )
            report.alerts_resolved += res.rowcount or 0  # type: ignore[attr-defined]
    report.cells = len(groups)

    # Cells with no verifications left in the window disappear (no stale badges).
    stale = delete(AccuracyStat).where(AccuracyStat.window_days == window_days)
    if groups:
        keys = [(p, c, b) for p, c, b in groups]
        stale = stale.where(
            tuple_(
                AccuracyStat.platform_id, AccuracyStat.pincode_cluster, AccuracyStat.time_band
            ).not_in(keys)
        )
    report.removed = (await session.execute(stale)).rowcount or 0  # type: ignore[attr-defined]
    await session.flush()
    return report
