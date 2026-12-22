"""Savings jobs: per-checkout ledger update, hourly price alerts, monthly report."""

import logging
from dataclasses import asdict
from typing import Any

from app.db.session import get_sessionmaker
from app.savings.alerts import evaluate_alerts as _alerts
from app.savings.ledger import update_savings as _update
from app.savings.push import get_push_sender
from app.savings.report import monthly_report as _monthly

log = logging.getLogger(__name__)


async def update_savings(ctx: dict[str, Any], verification_id: str) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        report = await _update(session, ctx.get("redis"), verification_id)
    return asdict(report)


async def evaluate_alerts(ctx: dict[str, Any]) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        report = await _alerts(session, get_push_sender())
    log.info("evaluate_alerts: checked=%d notified=%d", report.checked, len(report.notified))
    return asdict(report)


async def monthly_report(ctx: dict[str, Any]) -> dict[str, Any]:
    async with get_sessionmaker()() as session, session.begin():
        report = await _monthly(session, get_push_sender())
    log.info(
        "monthly_report %s: groups=%d users=%d",
        report.month,
        report.groups,
        len(report.pushed_users),
    )
    return asdict(report)
