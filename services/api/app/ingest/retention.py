"""purge_images: screenshots are deleted after 7 days; raw OCR text is cleared after 30 days.

Parsed facts (prices, fees, totals) are kept."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Verification
from app.storage import ObjectStore

log = logging.getLogger(__name__)


@dataclass
class PurgeReport:
    images_deleted: int = 0
    raw_text_cleared: int = 0
    errors: int = 0


async def purge_images(
    session: AsyncSession,
    store: ObjectStore,
    *,
    now: datetime | None = None,
    retention_days: int = 7,
    raw_text_retention_days: int = 30,
    batch: int = 500,
) -> PurgeReport:
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=retention_days)
    text_cutoff = now - timedelta(days=raw_text_retention_days)
    report = PurgeReport()
    rows = (
        await session.scalars(
            select(Verification)
            .where(
                or_(
                    and_(Verification.created_at < cutoff, Verification.image_key.is_not(None)),
                    and_(
                        Verification.created_at < text_cutoff,
                        Verification.raw_blocks.is_not(None),
                    ),
                )
            )
            .order_by(Verification.created_at)
            .limit(batch)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for v in rows:
        if v.image_key and v.created_at < cutoff:
            try:
                await asyncio.to_thread(store.delete, v.image_key)
            except Exception:
                log.warning("could not delete screenshot for verification %s", v.id, exc_info=True)
                report.errors += 1
                continue
            v.image_key = None
            v.image_deleted_at = now
            report.images_deleted += 1
        if v.raw_blocks is not None and v.created_at < text_cutoff:
            v.raw_blocks = None
            report.raw_text_cleared += 1
    await session.flush()
    return report
