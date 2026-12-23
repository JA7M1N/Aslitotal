"""Ingestion jobs: parse a contributed screenshot, purge expired images daily."""

import logging
from dataclasses import asdict
from typing import Any

from app.config import get_settings
from app.db.session import get_sessionmaker
from app.flags import is_enabled
from app.ingest.process import process_verification
from app.ingest.retention import purge_images as _purge
from app.storage import get_store

log = logging.getLogger(__name__)


async def parse_verification(ctx: dict[str, Any], verification_id: str) -> dict[str, Any]:
    settings = get_settings()
    async with get_sessionmaker()() as session, session.begin():
        report = await process_verification(
            session,
            verification_id,
            llm_fallback=settings.parser_llm_fallback and await is_enabled(session, "llm_fallback"),
        )
    log.info(
        "parse_verification(%s): status=%s platform=%s consistent=%s fees=%d prices=%d",
        verification_id,
        report.status,
        report.platform_id,
        report.consistency_ok,
        report.fee_observations,
        report.price_observations,
    )
    redis = ctx.get("redis")
    if redis is not None:
        for listing_id in report.listing_ids:
            await redis.enqueue_job("match_listing", listing_id)
        if report.status == "parsed" and report.consistency_ok:
            await redis.enqueue_job("update_savings", verification_id)
        if report.quote_id and report.status == "parsed":
            await redis.enqueue_job("match_verification_to_quote", verification_id)
    return asdict(report)


async def purge_images(ctx: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    async with get_sessionmaker()() as session, session.begin():
        report = await _purge(session, get_store(), retention_days=settings.image_retention_days)
    log.info("purge_images: %s", asdict(report))
    return asdict(report)
