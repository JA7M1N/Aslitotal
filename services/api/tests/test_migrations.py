from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import alembic, recreate_database


async def _tables(url: str) -> set[str]:
    eng = create_async_engine(url)
    async with eng.connect() as c:
        rows = await c.execute(text("select tablename from pg_tables where schemaname = 'public'"))
        names = {r[0] for r in rows}
    await eng.dispose()
    return names


async def test_upgrade_downgrade_upgrade() -> None:
    url = await recreate_database("aslitotal_migrations_test")
    alembic(url, "upgrade", "head")
    assert (
        len(await _tables(url) - {"alembic_version"}) == 43
    )  # 29 core + 1 (0004) + 2 (0006) + 5 (0007) + 1 (0008) + affiliate_programs (0009)
    alembic(url, "downgrade", "base")
    assert await _tables(url) <= {"alembic_version"}
    alembic(url, "upgrade", "head")
    assert "price_observations" in await _tables(url)
