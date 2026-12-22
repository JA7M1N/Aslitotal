"""Store affiliate conversions (postbacks and CSV imports), deduplicated by network + txn id."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, literal_column, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate.networks import Conversion, PostbackError, TemplateNetwork
from app.db.models import AffiliateClick, AffiliateConversion

MAX_CSV_ROWS = 20_000


@dataclass
class StoreResult:
    conversion_id: str
    duplicate: bool
    known_click: bool


async def store_conversion(
    session: AsyncSession, network: str, c: Conversion, source: str = "postback"
) -> StoreResult:
    """Insert, or update status/amounts if the network re-sends the same transaction."""
    click = await session.scalar(
        select(AffiliateClick).where(AffiliateClick.click_ref == c.click_ref)
    )
    now = datetime.now(UTC)
    stmt = insert(AffiliateConversion).values(
        network=network,
        transaction_id=c.transaction_id,
        click_ref=c.click_ref,
        amount_paise=c.amount_paise,
        order_amount_paise=c.order_amount_paise,
        status=c.status,
        platform_id=click.platform_id if click is not None else None,
        source=source,
    )
    upsert: Any = stmt.on_conflict_do_update(
        index_elements=["network", "transaction_id"],
        set_={
            "status": stmt.excluded.status,
            "amount_paise": stmt.excluded.amount_paise,
            "order_amount_paise": func.coalesce(
                stmt.excluded.order_amount_paise, AffiliateConversion.order_amount_paise
            ),
            "updated_at": now,
        },
    ).returning(AffiliateConversion.id, literal_column("(xmax = 0)").label("inserted"))
    row = (await session.execute(upsert)).one()
    return StoreResult(str(row.id), duplicate=not row.inserted, known_click=click is not None)


@dataclass
class ImportReport:
    rows: int
    inserted: int
    updated: int
    skipped: list[dict[str, Any]]


async def import_csv(session: AsyncSession, network: TemplateNetwork, content: str) -> ImportReport:
    """For networks without postbacks: their conversions export, same column names as postbacks."""
    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames:
        raise PostbackError("empty CSV")
    report = ImportReport(0, 0, 0, [])
    for n, raw in enumerate(reader, start=2):  # line 1 is the header
        if report.rows >= MAX_CSV_ROWS:
            raise PostbackError(f"CSV has more than {MAX_CSV_ROWS} rows; split it")
        report.rows += 1
        params = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        try:
            conv = network.parse_postback(params)
        except PostbackError as e:
            report.skipped.append({"line": n, "reason": str(e)})
            continue
        if conv is None:
            report.skipped.append({"line": n, "reason": "missing sub_id or transaction id"})
            continue
        res = await store_conversion(session, network.name, conv, source="csv")
        if res.duplicate:
            report.updated += 1
        else:
            report.inserted += 1
    return report


async def revenue_report(session: AsyncSession, months: int) -> list[dict[str, Any]]:
    """Clicks, conversions and commission by IST month x platform x network."""
    sql = text(
        """
        WITH c AS (
          SELECT to_char(ts AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM') AS month,
                 platform_id::text AS platform_id, coalesce(network, 'none') AS network,
                 count(*) AS clicks
          FROM affiliate_clicks
          WHERE ts >= date_trunc('month', now() AT TIME ZONE 'Asia/Kolkata')
                      - make_interval(months => :back)
          GROUP BY 1, 2, 3
        ), v AS (
          SELECT to_char(ac.ts AT TIME ZONE 'Asia/Kolkata', 'YYYY-MM') AS month,
                 coalesce(ac.platform_id::text, 'unknown') AS platform_id, ac.network,
                 count(*) FILTER (WHERE ac.status <> 'rejected') AS conversions,
                 coalesce(sum(ac.amount_paise) FILTER (WHERE ac.status IN ('approved', 'paid')), 0)
                   AS revenue_paise,
                 coalesce(sum(ac.amount_paise) FILTER (WHERE ac.status = 'pending'), 0)
                   AS pending_paise
          FROM affiliate_conversions ac
          WHERE ac.ts >= date_trunc('month', now() AT TIME ZONE 'Asia/Kolkata')
                         - make_interval(months => :back)
          GROUP BY 1, 2, 3
        )
        SELECT coalesce(c.month, v.month) AS month,
               coalesce(c.platform_id, v.platform_id) AS platform_id,
               coalesce(c.network, v.network) AS network,
               coalesce(c.clicks, 0) AS clicks,
               coalesce(v.conversions, 0) AS conversions,
               coalesce(v.revenue_paise, 0) AS revenue_paise,
               coalesce(v.pending_paise, 0) AS pending_paise
        FROM c FULL OUTER JOIN v
          ON c.month = v.month AND c.platform_id = v.platform_id AND c.network = v.network
        ORDER BY 1 DESC, 2, 3
        """
    )
    rows = (await session.execute(sql, {"back": max(months - 1, 0)})).mappings().all()
    return [
        {
            **dict(r),
            "clicks": int(r["clicks"]),
            "conversions": int(r["conversions"]),
            "revenue_paise": int(r["revenue_paise"]),
            "pending_paise": int(r["pending_paise"]),
        }
        for r in rows
    ]
