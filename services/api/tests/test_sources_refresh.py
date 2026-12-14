import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.import_golden import import_golden
from app.config import Settings
from app.db import models as m
from app.db.seed import seed
from app.location.import_pincodes import import_pincodes
from app.sources.flags import to_flags
from app.sources.refresh import refresh_golden_prices
from app.sources.registry import build_adapters
from asli_core.domain import MatchStatus, PlatformId
from asli_core.sources import AdapterRunner, ComplianceFlags
from asli_core.sources.mock import MockAdapter
from asli_core.sources.runner import InMemoryTokenBucket

FIX = Path(__file__).resolve().parents[1] / "fixtures"
CLUSTER = "tdr1w"  # 560034 and 560095 in the fixture


@pytest.fixture
async def data(db: AsyncSession) -> AsyncSession:
    await seed(db)
    with (FIX / "pincodes_sample.csv").open() as fh:
        await import_pincodes(db, fh)
    with (FIX / "golden_sample.csv").open() as fh:
        await import_golden(db, fh)
    await db.flush()
    return db


def runner_for(db: AsyncSession, adapters: dict[str, object], env: str = "test") -> AdapterRunner:
    async def loader(adapter_id: str) -> ComplianceFlags | None:
        row = await db.get(m.DataSourceFlags, adapter_id)
        if row is not None:
            await db.refresh(row)
        return to_flags(row) if row else None

    return AdapterRunner(
        adapters,  # type: ignore[arg-type]
        loader,
        InMemoryTokenBucket(),
        environment=env,
        kill_switch=False,
    )


async def test_refresh_populates_observations_with_mock(data: AsyncSession) -> None:
    adapters = await build_adapters(data, Settings(environment="test"))
    assert set(adapters) == {"mock"}
    runner = runner_for(data, adapters)
    report = await refresh_golden_prices(
        data, runner, CLUSTER, platforms=(PlatformId.ZEPTO, PlatformId.BLINKIT)
    )
    pins = report.pincodes
    assert len(pins) >= 2 and "560034" in pins
    assert report.blocked is None and report.errors == 0
    assert report.fetched == 100  # 50 golden x 2 platforms
    assert report.observations == 100 * len(pins)

    n_obs = (await data.execute(select(func.count()).select_from(m.PriceObservation))).scalar_one()
    assert n_obs == report.observations
    listing = (await data.execute(select(m.PlatformListing).limit(1))).scalar_one()
    assert listing.match_status is MatchStatus.CONFIRMED and listing.product_id
    assert listing.platform_ref.startswith("mock-")
    obs = (await data.execute(select(m.PriceObservation).limit(1))).scalar_one()
    assert obs.source.value == "mock" and 0 < obs.confidence <= 1

    # Second run within 60 min skips everything; listings are not duplicated.
    again = await refresh_golden_prices(
        data, runner, CLUSTER, platforms=(PlatformId.ZEPTO, PlatformId.BLINKIT)
    )
    assert again.fetched == 0 and again.skipped_fresh == 100
    # ...but runs again once the data is older than the configured age.
    later = await refresh_golden_prices(
        data,
        runner,
        CLUSTER,
        platforms=(PlatformId.ZEPTO,),
        now=datetime.now(UTC) + timedelta(minutes=61),
    )
    assert later.fetched == 50
    n_listings = (
        await data.execute(select(func.count()).select_from(m.PlatformListing))
    ).scalar_one()
    assert n_listings == 100


async def test_refresh_blocked_logs_and_writes_nothing(
    data: AsyncSession, caplog: pytest.LogCaptureFixture
) -> None:
    flags = await data.get(m.DataSourceFlags, "licensed_provider")
    assert flags is not None and not flags.enabled
    caplog.set_level(logging.WARNING)
    runner = runner_for(data, {"licensed_provider": object()})
    report = await refresh_golden_prices(data, runner, CLUSTER, adapter_id="licensed_provider")
    assert report.blocked == "disabled" and report.fetched == 0
    assert "adapter blocked by compliance flags" in caplog.text
    assert (
        await data.execute(select(func.count()).select_from(m.PriceObservation))
    ).scalar_one() == 0


async def test_mock_flags(data: AsyncSession) -> None:
    mock = await data.get(m.DataSourceFlags, "mock")
    assert mock is not None
    adapters = {"mock": MockAdapter([])}
    mock.tos_reviewed = False
    await data.flush()
    # Non-production: an unreviewed mock still runs (dev exception)...
    ok = await refresh_golden_prices(
        data, runner_for(data, adapters), CLUSTER, platforms=(PlatformId.ZEPTO,)
    )
    assert ok.blocked is None
    # ...production: blocked.
    prod = await refresh_golden_prices(data, runner_for(data, adapters, env="production"), CLUSTER)
    assert prod.blocked == "tos_not_reviewed"
    # enabled=false blocks it everywhere.
    mock.enabled = False
    await data.flush()
    off = await refresh_golden_prices(data, runner_for(data, adapters), CLUSTER)
    assert off.blocked == "disabled"


async def test_unknown_cluster_is_noop(data: AsyncSession) -> None:
    report = await refresh_golden_prices(data, runner_for(data, {}), "zzzzz")
    assert report.pincodes == [] and report.fetched == 0


async def test_build_adapters_production_has_no_mock(data: AsyncSession, tmp_path: Path) -> None:
    assert await build_adapters(data, Settings(environment="production")) == {}
    mapping = (
        Path(__file__).resolve().parents[3]
        / "packages/core/asli_core/sources/provider_mapping.example.yaml"
    )
    s = Settings(
        environment="production",
        provider_base_url="https://p.test",
        provider_api_key="k",
        provider_mapping_path=str(mapping),
    )
    assert set(await build_adapters(data, s)) == {"licensed_provider"}
    missing = s.model_copy(update={"provider_mapping_path": str(tmp_path / "nope.yaml")})
    assert await build_adapters(data, missing) == {}
