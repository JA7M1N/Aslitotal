"""purge_images: enforce the 7-day retention of uploaded screenshots and raw OCR text."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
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
    batch: int = 500,
) -> PurgeReport:
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=retention_days)
    report = PurgeReport()
    rows = (
        await session.scalars(
            select(Verification)
            .where(
                Verification.created_at < cutoff,
                or_(Verification.image_key.is_not(None), Verification.raw_blocks.is_not(None)),
            )
            .order_by(Verification.created_at)
            .limit(batch)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for v in rows:
        if v.image_key:
            try:
                await asyncio.to_thread(store.delete, v.image_key)
            except Exception:
                log.warning("could not delete screenshot for verification %s", v.id, exc_info=True)
                report.errors += 1
                continue
            v.image_key = None
            v.image_deleted_at = now
            report.images_deleted += 1
        if v.raw_blocks is not None:
            v.raw_blocks = None
            report.raw_text_cleared += 1
    await session.flush()
    return report
