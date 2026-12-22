"""Read aggregated cells for B2B callers. Only b2b_daily is read: never raw observations."""

from __future__ import annotations

import re
import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.b2b.plans import PlanLimits
from app.db.models import B2BDaily, Pincode
from app.errors import ApiError
from asli_core.domain import PlatformId

CELL_FIELDS = (
    "median_price_paise",
    "min_price_paise",
    "in_stock_rate",
    "low_30d_paise",
    "median_mrp_paise",
    "discount_vs_mrp_pct",
    "fee_load_500_paise",
    "fee_load_500_verified_paise",
)


def split_csv(v: str | None) -> list[str]:
    return [x.strip() for x in (v or "").split(",") if x.strip()]


def valid_uuids(ids: list[str]) -> list[str]:
    out = []
    for i in ids:
        try:
            out.append(str(uuid.UUID(i)))
        except ValueError:
            raise ApiError(422, "bad_product_id", f"not a product id: {i[:40]!r}") from None
    return out


def valid_platforms(ids: list[str]) -> list[str]:
    known = {p.value for p in PlatformId}
    bad = [i for i in ids if i not in known]
    if bad:
        raise ApiError(422, "bad_platform", f"unknown platform: {bad[0][:40]!r}")
    return ids


PINCODE = re.compile(r"^[1-9][0-9]{5}$")


def valid_pincodes(pins: list[str]) -> list[str]:
    bad = [p for p in pins if not PINCODE.match(p)]
    if bad:
        raise ApiError(422, "bad_pincode", f"not a pincode: {bad[0][:20]!r}")
    return pins


async def clusters_for(session: AsyncSession, pincodes: list[str]) -> dict[str, str]:
    if not pincodes:
        return {}
    rows = await session.execute(
        select(Pincode.pincode, Pincode.cluster_id).where(Pincode.pincode.in_(pincodes))
    )
    return {p: c for p, c in rows if c}


def date_window(
    limits: PlanLimits, frm: date | None, to: date | None, today: date
) -> tuple[date, date]:
    to = to or today
    frm = frm or to - timedelta(days=29)
    if frm > to:
        raise ApiError(422, "bad_range", "from must be on or before to")
    if (today - frm).days > limits.history_days:
        raise ApiError(
            403, "plan_limit", f"your plan includes {limits.history_days} days of history"
        )
    return frm, to


def cell_out(c: B2BDaily) -> dict[str, Any]:
    out: dict[str, Any] = {
        "product_id": str(c.product_id),
        "platform_id": c.platform_id.value,
        "cluster_id": c.cluster_id,
        "day": c.day.isoformat(),
        "suppressed": c.suppressed,
        "provider_data_only": c.licensed_only,
        "observations": c.obs_count,
    }
    for f in CELL_FIELDS:
        out[f] = None if c.suppressed else getattr(c, f)
    return out


async def read_cells(
    session: AsyncSession,
    product_ids: list[str],
    clusters: list[str],
    frm: date,
    to: date,
    platforms: list[str],
) -> list[B2BDaily]:
    q = select(B2BDaily).where(
        B2BDaily.product_id.in_(product_ids), B2BDaily.day >= frm, B2BDaily.day <= to
    )
    if clusters:
        q = q.where(B2BDaily.cluster_id.in_(clusters))
    if platforms:
        q = q.where(B2BDaily.platform_id.in_(platforms))
    q = q.order_by(B2BDaily.day, B2BDaily.product_id, B2BDaily.platform_id, B2BDaily.cluster_id)
    return list(await session.scalars(q.limit(50_000)))
