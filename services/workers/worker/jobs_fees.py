"""Hourly fee drift detection."""

import logging
from dataclasses import asdict
from typing import Any

from app.db.session import get_sessionmaker
from app.fees.drift import detect_fee_drift as _detect

log = logging.getLogger(__name__)


async def detect_fee_drift(ctx: dict[str, Any]) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        report = await _detect(session)
    if report.alerts:
        log.warning("fee drift alerts: %s", report.alerts)
    return asdict(report)
