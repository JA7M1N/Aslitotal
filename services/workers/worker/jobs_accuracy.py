"""Accuracy loop jobs: link a verification to its quote; recompute accuracy stats."""

import logging
from dataclasses import asdict
from typing import Any

from app.accuracy.match import match_verification_to_quote as _match
from app.accuracy.stats import compute_accuracy_stats as _stats
from app.db.session import get_sessionmaker

log = logging.getLogger(__name__)


async def match_verification_to_quote(ctx: dict[str, Any], verification_id: str) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        report = await _match(session, verification_id)
    log.info("match_verification_to_quote(%s): %s", verification_id, asdict(report))
    return asdict(report)


async def compute_accuracy_stats(ctx: dict[str, Any]) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        report = await _stats(session)
    if report.alerts_opened:
        log.warning("quote bias alerts opened: %s", report.alerts_opened)
    return asdict(report)
