"""Load ComplianceFlags from the data_source_flags table."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import DataSourceFlags
from asli_core.sources import ComplianceFlags
from asli_core.sources.runner import FlagsLoader


def to_flags(row: DataSourceFlags) -> ComplianceFlags:
    return ComplianceFlags(
        adapter_id=row.adapter_id,
        tos_reviewed=row.tos_reviewed,
        legal_opinion_ref=row.legal_opinion_ref,
        max_rps=row.max_rps,
        allowed_uses={u for u in row.allowed_uses if u in ("consumer", "b2b")},  # type: ignore[misc]
        enabled=row.enabled,
    )


def db_flags_loader(sessionmaker: async_sessionmaker[AsyncSession]) -> FlagsLoader:
    """Reads flags fresh on every call so admin changes apply immediately."""

    async def load(adapter_id: str) -> ComplianceFlags | None:
        async with sessionmaker() as session:
            row = await session.get(DataSourceFlags, adapter_id)
            return to_flags(row) if row else None

    return load
