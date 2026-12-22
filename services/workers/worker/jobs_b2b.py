"""B2B jobs: nightly aggregation, monthly fee index, CSV exports."""

import logging
from dataclasses import asdict
from datetime import date
from typing import Any

from app.b2b.aggregate import build_b2b_daily as _daily
from app.b2b.aggregate import build_fee_index_monthly as _fee_index
from app.b2b.aggregate import previous_month, yesterday_ist
from app.b2b.export import build_export
from app.db.session import get_sessionmaker
from app.storage import get_store

log = logging.getLogger(__name__)


async def build_b2b_daily(ctx: dict[str, Any], day: str | None = None) -> dict[str, Any]:
    d = date.fromisoformat(day) if day else yesterday_ist()
    async with get_sessionmaker()() as session, session.begin():
        rep = await _daily(session, d)
    log.info("build_b2b_daily %s: cells=%d suppressed=%d", rep.day, rep.cells, rep.suppressed)
    return asdict(rep)


async def build_fee_index_monthly(ctx: dict[str, Any], month: str | None = None) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        rep = await _fee_index(session, month or previous_month())
    log.info("build_fee_index_monthly %s: rows=%d", rep.month, rep.rows)
    return asdict(rep)


async def build_b2b_export(ctx: dict[str, Any], export_id: str) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        exp = await build_export(session, export_id, get_store())
        out = {"export_id": export_id, "status": exp.status, "rows": exp.row_count}
    return out
