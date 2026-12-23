"""Price refresh jobs."""

import logging
from dataclasses import asdict
from typing import Any

from app.config import get_settings
from app.db.session import get_sessionmaker
from app.ops import mark_adapter_blocked
from app.sources.refresh import refresh_golden_prices as _refresh
from app.sources.registry import build_runner

log = logging.getLogger(__name__)


async def refresh_golden_prices(
    ctx: dict[str, Any], pincode_cluster: str, adapter_id: str | None = None
) -> dict[str, Any]:
    settings = get_settings()
    sessionmaker = get_sessionmaker()
    runner = await build_runner(sessionmaker, settings, redis=ctx.get("redis"))
    adapter = adapter_id or settings.price_adapter
    async with sessionmaker() as session, session.begin():
        report = await _refresh(
            session,
            runner,
            pincode_cluster,
            adapter_id=adapter,
            min_age_minutes=settings.refresh_min_age_minutes,
        )
    if report.blocked:
        if ctx.get("redis") is not None:
            await mark_adapter_blocked(ctx["redis"], adapter, report.blocked)
        log.warning(
            "refresh_golden_prices(%s): adapter blocked by compliance flags (%s)",
            pincode_cluster,
            report.blocked,
        )
    else:
        log.info("refresh_golden_prices(%s): %s", pincode_cluster, asdict(report))
    return asdict(report)
