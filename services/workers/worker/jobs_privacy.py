"""Privacy jobs: user data export and the daily retention sweep."""

import logging
from typing import Any

from app.config import get_settings
from app.db.session import get_sessionmaker
from app.ops import heartbeat, watchdog
from app.privacy.export import build_user_export as _export
from app.privacy.retention import run_retention as _retention
from app.storage import get_store

log = logging.getLogger(__name__)


async def build_user_export(ctx: dict[str, Any], export_id: str) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        exp = await _export(session, export_id, get_store())
        return {"export_id": export_id, "status": exp.status}


async def run_retention(ctx: dict[str, Any]) -> dict[str, Any]:
    redis = ctx.get("redis")
    try:
        async with get_sessionmaker()() as session, session.begin():
            rep = await _retention(session, get_store())
    except Exception as e:
        if redis is not None:
            await heartbeat(redis, "run_retention", False, type(e).__name__)
        raise
    if redis is not None:
        await heartbeat(redis, "run_retention", True)
    log.info("run_retention: %s", rep.as_dict())
    return rep.as_dict()


async def ops_watchdog(ctx: dict[str, Any]) -> dict[str, Any]:
    """Every minute: evaluate alert rules and post new alerts to ALERT_WEBHOOK_URL."""
    async with get_sessionmaker()() as session:
        return await watchdog(session, ctx["redis"], get_settings().alert_webhook_url)
