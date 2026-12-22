"""Test fixtures: a migrated throwaway database plus a per-test transactional session."""

import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TYPE_CHECKING

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("LOAD_FEE_RULES_ON_STARTUP", "0")

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from httpx import AsyncClient  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine  # noqa: E402

from app.config import get_settings  # noqa: E402

if TYPE_CHECKING:
    from tests.support import FakeQueue

API_DIR = Path(__file__).resolve().parents[1]


def _url_for(db_name: str) -> str:
    return make_url(get_settings().database_url).set(database=db_name).render_as_string(False)


async def recreate_database(db_name: str) -> str:
    url = make_url(get_settings().database_url)
    conn = await asyncpg.connect(
        user=url.username,
        password=url.password,
        host=url.host,
        port=url.port or 5432,
        database="postgres",
    )
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')
        await conn.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await conn.close()
    return _url_for(db_name)


def alembic(url: str, *args: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=API_DIR,
        env={**os.environ, "DATABASE_URL": url},
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
async def test_db_url() -> str:
    url = await recreate_database("aslitotal_test")
    alembic(url, "upgrade", "head")
    return url


@pytest.fixture(scope="session")
async def engine(test_db_url: str) -> AsyncIterator[AsyncEngine]:
    eng = create_async_engine(test_db_url)
    yield eng
    await eng.dispose()


@pytest.fixture
async def db(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Session inside an outer transaction that is rolled back after each test."""
    async with engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()


# --- Shared catalogue / compare fixtures (Prompts 10+) --------------------------------------
# Test modules may override these with their own fixtures of the same name.


@pytest.fixture
async def catalog(db: AsyncSession) -> AsyncSession:
    from tests.support import make_catalog

    return await make_catalog(db)


@pytest.fixture
async def priced(catalog: AsyncSession) -> AsyncSession:
    from tests.support import make_priced

    return await make_priced(catalog)


@pytest.fixture
def queue() -> "FakeQueue":
    from tests.support import FakeQueue

    return FakeQueue()


@pytest.fixture
async def client(priced: AsyncSession, queue: "FakeQueue") -> "AsyncIterator[AsyncClient]":
    from tests.support import make_client

    async for c in make_client(priced, queue):
        yield c


@pytest.fixture
async def bare_client(catalog: AsyncSession, queue: "FakeQueue") -> "AsyncIterator[AsyncClient]":
    """Catalogue and fee rules but no prices."""
    from tests.support import make_client

    async for c in make_client(catalog, queue):
        yield c
