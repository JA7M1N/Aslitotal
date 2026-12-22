"""Async CSV exports: queued by the API, built by the worker, fetched via a signed URL."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.b2b.query import CELL_FIELDS, cell_out, read_cells
from app.db.models import B2BExport
from app.storage import B2B_EXPORT_PREFIX, ObjectStore

COLUMNS = (
    "day",
    "product_id",
    "platform_id",
    "cluster_id",
    "suppressed",
    "provider_data_only",
    "observations",
    *CELL_FIELDS,
)


async def build_export(session: AsyncSession, export_id: str, store: ObjectStore) -> B2BExport:
    exp = await session.get(B2BExport, export_id)
    if exp is None:
        raise LookupError(export_id)
    if exp.status == "done":
        return exp
    exp.status = "running"
    await session.flush()
    try:
        p = exp.params
        cells = await read_cells(
            session,
            p["product_ids"],
            p.get("clusters", []),
            date.fromisoformat(p["from"]),
            date.fromisoformat(p["to"]),
            p.get("platforms", []),
        )
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for c in cells:
            w.writerow(cell_out(c))
        key = f"{B2B_EXPORT_PREFIX}{exp.org_id}/{exp.id}.csv"
        store.put_bytes(key, buf.getvalue().encode(), "text/csv")
        exp.object_key = key
        exp.row_count = len(cells)
        exp.status = "done"
    except Exception as e:  # noqa: BLE001 - the error is shown to the org
        exp.status = "failed"
        exp.error = type(e).__name__
    exp.finished_at = datetime.now(UTC)
    await session.flush()
    return exp
