"""Daily retention sweep. Periods are documented in docs/retention.md and set in app.config."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import models as m
from app.ingest.retention import purge_images
from app.privacy.deletion import finalize_deletions
from app.storage import ObjectStore

log = logging.getLogger(__name__)


@dataclass
class RetentionReport:
    images: dict[str, int] = field(default_factory=dict)
    quotes_deleted: int = 0
    affiliate_clicks_deleted: int = 0
    notification_logs_deleted: int = 0
    b2b_usage_deleted: int = 0
    user_exports_deleted: int = 0
    accounts_finalized: int = 0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


async def _delete_older(session: AsyncSession, model: Any, col: Any, cutoff: datetime) -> int:
    res = await session.execute(delete(model).where(col < cutoff))
    return int(res.rowcount or 0)  # type: ignore[attr-defined]


async def run_retention(
    session: AsyncSession,
    store: ObjectStore,
    *,
    now: datetime | None = None,
    settings: Settings | None = None,
) -> RetentionReport:
    s = settings or get_settings()
    now = now or datetime.now(UTC)
    rep = RetentionReport()
    img = await purge_images(
        session,
        store,
        now=now,
        retention_days=s.image_retention_days,
        raw_text_retention_days=s.raw_ocr_retention_days,
    )
    rep.images = asdict(img)
    # Quote options cascade; verifications keep their facts (quote_id is set to NULL).
    rep.quotes_deleted = await _delete_older(
        session, m.Quote, m.Quote.created_at, now - timedelta(days=s.quote_retention_days)
    )
    rep.affiliate_clicks_deleted = await _delete_older(
        session,
        m.AffiliateClick,
        m.AffiliateClick.ts,
        now - timedelta(days=s.affiliate_click_retention_days),
    )
    analytics_cutoff = now - timedelta(days=s.analytics_retention_days)
    rep.notification_logs_deleted = await _delete_older(
        session, m.NotificationLog, m.NotificationLog.sent_at, analytics_cutoff
    )
    rep.b2b_usage_deleted = await _delete_older(
        session, m.B2BUsage, m.B2BUsage.ts, analytics_cutoff
    )

    export_cutoff = now - timedelta(days=s.user_export_retention_days)
    old_exports = (
        await session.scalars(select(m.DataExport).where(m.DataExport.created_at < export_cutoff))
    ).all()
    for e in old_exports:
        if e.object_key:
            try:
                await asyncio.to_thread(store.delete, e.object_key)
            except Exception:
                log.warning("retention: could not delete export %s", e.id, exc_info=True)
                continue
        await session.delete(e)
        rep.user_exports_deleted += 1
    rep.accounts_finalized = (await finalize_deletions(session, now=now)).users_removed
    await session.flush()
    return rep
