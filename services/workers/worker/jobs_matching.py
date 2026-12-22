"""Matching jobs. The sentence encoder is loaded once per worker process (get_encoder cache)."""

import logging
from typing import Any

from app.db.session import get_sessionmaker
from app.matching.service import match_listing as _match
from app.matching.service import rebuild_embeddings as _rebuild

log = logging.getLogger(__name__)


async def match_listing(ctx: dict[str, Any], listing_id: str) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        out = await _match(session, listing_id)
    if out.result is None:
        return {"listing_id": listing_id, "skipped": out.skipped}
    r = out.result
    log.info("match_listing(%s): %s %.3f -> %s", listing_id, r.status, r.score, r.product_id)
    return {
        "listing_id": listing_id,
        "status": r.status,
        "score": r.score,
        "product_id": r.product_id,
    }


async def rebuild_embeddings(ctx: dict[str, Any], force: bool = False) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        n = await _rebuild(session, force=force)
    log.info("rebuild_embeddings: %d products encoded", n)
    return {"encoded": n}
