"""Platform coverage writes. Also called by contribution parsing (Prompt 6)."""

from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PlatformCoverage
from asli_core.domain import CoverageStatus, PlatformId


async def record_coverage(
    session: AsyncSession,
    platform_id: PlatformId,
    pincode: str,
    status: CoverageStatus,
    source: str,
    observed_at: datetime | None = None,
) -> None:
    """Upsert one coverage row. An older observation never overwrites a newer one."""
    observed_at = observed_at or datetime.now(UTC)
    stmt = insert(PlatformCoverage).values(
        platform_id=platform_id,
        pincode=pincode,
        status=status,
        observed_at=observed_at,
        source=source,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[PlatformCoverage.platform_id, PlatformCoverage.pincode],
        set_={
            "status": stmt.excluded.status,
            "observed_at": stmt.excluded.observed_at,
            "source": stmt.excluded.source,
        },
        where=stmt.excluded.observed_at >= PlatformCoverage.observed_at,
    )
    await session.execute(stmt)
