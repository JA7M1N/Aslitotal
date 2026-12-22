"""Daily B2B cells and the monthly city fee index.

Everything reads `b2b_eligible_observations` (migration 0010), the single definition of which
rows may feed B2B data. Cells with fewer than MIN_CONTRIBUTORS distinct contributors are
stored as suppressed (no values) unless all their rows come from provider data.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.fees.store import get_active_rule_set
from asli_core.domain import PlatformId
from asli_core.fees.engine import FeeContext, compute_fees

IST = ZoneInfo("Asia/Kolkata")
MIN_CONTRIBUTORS = 5
FEE_INDEX_MIN_ORDERS = 5
BASKET_PAISE = 50_000  # the "typical ₹500 basket"
VERIFIED_MIN_ORDERS = 3


async def set_mock_visibility(session: AsyncSession, include: bool | None = None) -> None:
    """Mock rows count only outside production (and only for this transaction)."""
    if include is None:
        include = get_settings().environment != "production"
    await session.execute(
        text("SELECT set_config('asli.b2b_include_mock', :v, true)"),
        {"v": "on" if include else "off"},
    )


def ist_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(0), IST)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


@dataclass
class DailyReport:
    day: str
    cells: int = 0
    suppressed: int = 0
    fee_loads: int = 0
    notes: list[str] = field(default_factory=list)


CELLS_SQL = text(
    """
    SELECT product_id, platform_id::text AS platform_id, cluster_id,
           percentile_disc(0.5) WITHIN GROUP (ORDER BY price_paise) AS median_price,
           min(price_paise) AS min_price,
           avg(CASE WHEN in_stock THEN 1.0 ELSE 0.0 END) AS in_stock_rate,
           count(*) AS obs_count,
           count(DISTINCT contributor_user_id) AS contributors,
           bool_and(source::text IN ('licensed', 'mock')) AS provider_only,
           percentile_disc(0.5) WITHIN GROUP (ORDER BY mrp_paise) AS median_mrp,
           min(city) AS city
    FROM b2b_eligible_observations
    WHERE observed_at >= :start AND observed_at < :end AND cluster_id IS NOT NULL
    GROUP BY product_id, platform_id, cluster_id
    """
)

LOW30_SQL = text(
    """
    SELECT product_id, platform_id::text AS platform_id, cluster_id, min(price_paise) AS low
    FROM b2b_eligible_observations
    WHERE observed_at >= :start AND observed_at < :end AND cluster_id IS NOT NULL
    GROUP BY product_id, platform_id, cluster_id
    """
)

VERIFIED_FEES_SQL = text(
    """
    SELECT fo.platform_id::text AS platform_id, pc.cluster_id, fo.verification_id,
           sum(fo.amount_paise) AS fees
    FROM fee_observations fo
    JOIN pincodes pc ON pc.pincode = fo.pincode
    WHERE fo.verification_id IS NOT NULL
      AND fo.observed_at >= :start AND fo.observed_at < :end
      AND fo.cart_subtotal_paise BETWEEN :lo AND :hi
      AND pc.cluster_id IS NOT NULL
    GROUP BY 1, 2, 3
    """
)

UPSERT_SQL = text(
    """
    INSERT INTO b2b_daily (product_id, platform_id, cluster_id, day, suppressed, licensed_only,
        obs_count, distinct_contributors, median_price_paise, min_price_paise, in_stock_rate,
        low_30d_paise, median_mrp_paise, discount_vs_mrp_pct, fee_load_500_paise,
        fee_load_500_verified_paise, computed_at)
    VALUES (:product_id, CAST(:platform_id AS platform_id), :cluster_id, :day, :suppressed,
        :licensed_only, :obs_count, :contributors, :median_price, :min_price, :in_stock_rate,
        :low30, :median_mrp, :discount, :fee_load, :fee_load_verified, now())
    ON CONFLICT (product_id, platform_id, cluster_id, day) DO UPDATE SET
        suppressed = EXCLUDED.suppressed, licensed_only = EXCLUDED.licensed_only,
        obs_count = EXCLUDED.obs_count, distinct_contributors = EXCLUDED.distinct_contributors,
        median_price_paise = EXCLUDED.median_price_paise,
        min_price_paise = EXCLUDED.min_price_paise, in_stock_rate = EXCLUDED.in_stock_rate,
        low_30d_paise = EXCLUDED.low_30d_paise, median_mrp_paise = EXCLUDED.median_mrp_paise,
        discount_vs_mrp_pct = EXCLUDED.discount_vs_mrp_pct,
        fee_load_500_paise = EXCLUDED.fee_load_500_paise,
        fee_load_500_verified_paise = EXCLUDED.fee_load_500_verified_paise,
        computed_at = now()
    """
)


async def _engine_fee_load(
    session: AsyncSession, platform: str, city: str, cluster_pincode: str, at: datetime
) -> int | None:
    rs = await get_active_rule_set(session, PlatformId(platform), cluster_pincode, city, at, None)
    if rs is None:
        return None
    ctx = FeeContext(
        platform_id=PlatformId(platform), pincode=cluster_pincode, city=city, local_time=time(13, 0)
    )
    return compute_fees(rs, BASKET_PAISE, ctx).total_expected


async def build_b2b_daily(
    session: AsyncSession, day: date, include_mock: bool | None = None
) -> DailyReport:
    await set_mock_visibility(session, include_mock)
    start, end = ist_bounds(day)
    rep = DailyReport(day=day.isoformat())
    cells = (await session.execute(CELLS_SQL, {"start": start, "end": end})).mappings().all()
    if not cells:
        return rep
    low_start, _ = ist_bounds(day - timedelta(days=29))
    lows = {
        (str(r["product_id"]), r["platform_id"], r["cluster_id"]): int(r["low"])
        for r in (await session.execute(LOW30_SQL, {"start": low_start, "end": end})).mappings()
    }
    verified: dict[tuple[str, str], list[int]] = {}
    for r in (
        await session.execute(
            VERIFIED_FEES_SQL,
            {"start": low_start, "end": end, "lo": 40_000, "hi": 60_000},
        )
    ).mappings():
        verified.setdefault((r["platform_id"], r["cluster_id"]), []).append(int(r["fees"]))
    # One representative pincode per cluster for the fee engine.
    reps = {
        r[0]: (r[1], r[2])
        for r in await session.execute(
            text(
                "SELECT DISTINCT ON (cluster_id) cluster_id, pincode, city FROM pincodes "
                "WHERE cluster_id IS NOT NULL ORDER BY cluster_id, pincode"
            )
        )
    }
    at = end - timedelta(hours=1)
    fee_cache: dict[tuple[str, str], int | None] = {}
    for c in cells:
        key = (c["platform_id"], c["cluster_id"])
        if key not in fee_cache:
            pin, city = reps.get(c["cluster_id"], (None, c["city"]))
            fee_cache[key] = (
                await _engine_fee_load(session, c["platform_id"], city, pin, at) if pin else None
            )
        v = verified.get(key, [])
        provider_only = bool(c["provider_only"])
        suppressed = not provider_only and int(c["contributors"]) < MIN_CONTRIBUTORS
        median = int(c["median_price"])
        mrp = int(c["median_mrp"]) if c["median_mrp"] is not None else None
        values: dict[str, Any] = {
            "median_price": median,
            "min_price": int(c["min_price"]),
            "in_stock_rate": round(float(c["in_stock_rate"]), 4),
            "low30": lows.get((str(c["product_id"]), c["platform_id"], c["cluster_id"])),
            "median_mrp": mrp,
            "discount": round((mrp - median) * 100 / mrp, 2) if mrp else None,
            "fee_load": fee_cache[key],
            "fee_load_verified": int(statistics.median(v))
            if len(v) >= VERIFIED_MIN_ORDERS
            else None,
        }
        if suppressed:
            values = dict.fromkeys(values)
            rep.suppressed += 1
        if values["fee_load"] is not None:
            rep.fee_loads += 1
        await session.execute(
            UPSERT_SQL,
            {
                "product_id": str(c["product_id"]),
                "platform_id": c["platform_id"],
                "cluster_id": c["cluster_id"],
                "day": day,
                "suppressed": suppressed,
                "licensed_only": provider_only,
                "obs_count": int(c["obs_count"]),
                "contributors": int(c["contributors"]),
                **values,
            },
        )
        rep.cells += 1
    return rep


@dataclass
class FeeIndexReport:
    month: str
    rows: int = 0
    suppressed: int = 0


FEE_INDEX_SQL = text(
    """
    WITH orders AS (
      SELECT fo.platform_id::text AS platform_id, pc.city, fo.verification_id,
             sum(fo.amount_paise) AS total,
             jsonb_object_agg(fo.fee_type, fo.amount_paise) AS by_type
      FROM fee_observations fo
      JOIN pincodes pc ON pc.pincode = fo.pincode
      JOIN verifications v ON v.id = fo.verification_id
      WHERE fo.verification_id IS NOT NULL
        AND fo.observed_at >= :start AND fo.observed_at < :end
      GROUP BY 1, 2, 3
    )
    SELECT platform_id, city, count(*) AS orders, avg(total) AS avg_total,
           jsonb_agg(by_type) AS types
    FROM orders GROUP BY 1, 2
    """
)


async def build_fee_index_monthly(session: AsyncSession, month: str) -> FeeIndexReport:
    """month: YYYY-MM (IST). Cities with fewer than FEE_INDEX_MIN_ORDERS orders are left out."""
    y, mth = (int(x) for x in month.split("-"))
    first = date(y, mth, 1)
    nxt = date(y + (mth == 12), mth % 12 + 1, 1)
    start, _ = ist_bounds(first)
    end, _ = ist_bounds(nxt)
    rep = FeeIndexReport(month=month)
    rows = (await session.execute(FEE_INDEX_SQL, {"start": start, "end": end})).mappings().all()
    await session.execute(text("DELETE FROM fee_index_monthly WHERE month = :m"), {"m": month})
    for r in rows:
        n = int(r["orders"])
        if n < FEE_INDEX_MIN_ORDERS:
            rep.suppressed += 1
            continue
        counts: dict[str, int] = {}
        sums: dict[str, int] = {}
        for t in r["types"]:
            for fee_type, amount in t.items():
                sums[fee_type] = sums.get(fee_type, 0) + int(amount)
                if int(amount) > 0:
                    counts[fee_type] = counts.get(fee_type, 0) + 1
        await session.execute(
            text(
                "INSERT INTO fee_index_monthly (platform_id, city, month, orders, avg_fees_paise, "
                "fee_type_share, avg_fee_by_type_paise, computed_at) VALUES "
                "(CAST(:p AS platform_id), :city, :month, :n, :avg, CAST(:share AS jsonb), "
                "CAST(:avg_by AS jsonb), now())"
            ),
            {
                "p": r["platform_id"],
                "city": r["city"],
                "month": month,
                "n": n,
                "avg": round(float(r["avg_total"])),
                "share": _json({k: round(counts.get(k, 0) / n, 4) for k in sorted(sums)}),
                "avg_by": _json({k: round(sums[k] / n) for k in sorted(sums)}),
            },
        )
        rep.rows += 1
    return rep


def _json(v: Any) -> str:
    import json

    return json.dumps(v, sort_keys=True)


def previous_month(now: datetime | None = None) -> str:
    d = (now or datetime.now(UTC)).astimezone(IST).date().replace(day=1) - timedelta(days=1)
    return d.strftime("%Y-%m")


def yesterday_ist(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(IST).date() - timedelta(days=1)
