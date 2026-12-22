"""Privacy jobs: user data export and the daily retention sweep."""

import logging
from typing import Any

from app.db.session import get_sessionmaker
from app.privacy.export import build_user_export as _export
from app.privacy.retention import run_retention as _retention
from app.storage import get_store

log = logging.getLogger(__name__)


async def build_user_export(ctx: dict[str, Any], export_id: str) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        exp = await _export(session, export_id, get_store())
        return {"export_id": export_id, "status": exp.status}


async def run_retention(ctx: dict[str, Any]) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        rep = await _retention(session, get_store())
    log.info("run_retention: %s", rep.as_dict())
    return rep.as_dict()
