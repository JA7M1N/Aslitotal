"""Shared test helpers: catalogue with mock prices, fake queue and Google verifier, clients."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.import_golden import import_golden
from app.config import Settings
from app.db.seed import seed
from app.db.session import get_session
from app.errors import ApiError
from app.fees.store import sync_configs_from_disk
from app.jobs import get_job_queue
from app.location.import_pincodes import import_pincodes
from app.main import create_app
from app.redis_client import get_redis
from app.sources.refresh import refresh_golden_prices
from app.sources.registry import build_adapters
from app.tokens import GoogleIdentity, get_google_verifier
from tests.test_sources_refresh import CLUSTER, runner_for

FIX = Path(__file__).resolve().parents[1] / "fixtures"
PIN = "560034"


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue(self, function: str, *args: Any) -> None:
        self.jobs.append((function, args))


class FakeGoogle:
    def verify(self, id_token: str) -> GoogleIdentity:
        if not id_token.startswith("good-google-token-"):
            raise ApiError(401, "invalid_google_token", "Google sign-in failed")
        return GoogleIdentity(sub=id_token.removeprefix("good-google-token-"), email_verified=True)


async def _clear_redis() -> None:
    r = get_redis()
    for pattern in ("fees:active:*", "compare:*", "rl:*"):
        keys = [k async for k in r.scan_iter(pattern)]
        if keys:
            await r.delete(*keys)


async def make_catalog(db: AsyncSession) -> AsyncSession:
    await seed(db)
    with (FIX / "pincodes_sample.csv").open(newline="") as fh:
        await import_pincodes(db, fh)
    with (FIX / "golden_sample.csv").open(newline="") as fh:
        await import_golden(db, fh)
    await sync_configs_from_disk(db)
    await _clear_redis()
    return db


async def make_priced(catalog: AsyncSession) -> AsyncSession:
    adapters = await build_adapters(catalog, Settings(environment="test"))
    report = await refresh_golden_prices(catalog, runner_for(catalog, adapters), CLUSTER)
    assert report.fetched > 0 and report.blocked is None
    return catalog


async def make_client(db: AsyncSession, queue: FakeQueue) -> AsyncIterator[AsyncClient]:
    app = create_app()

    async def _session() -> AsyncIterator[AsyncSession]:
        yield db

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_job_queue] = lambda: queue
    app.dependency_overrides[get_google_verifier] = FakeGoogle
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


def admin_headers(role: str = "editor", email: str = "editor@test.local") -> dict[str, str]:
    """Bearer admin JWT for admin endpoints (no admin_users row needed)."""
    from app.admin.service import AdminPrincipal, issue_admin_token

    principal = AdminPrincipal("00000000-0000-7000-8000-000000000001", email, role)  # type: ignore[arg-type]
    return {"Authorization": f"Bearer {issue_admin_token(principal)}"}
