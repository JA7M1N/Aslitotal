"""Build the adapter set and runner for this process."""

import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import Product
from app.flags import is_enabled
from app.sources.flags import db_flags_loader
from asli_core.domain.normalise import compact_quantity
from asli_core.sources import AdapterRunner, DataSourceAdapter
from asli_core.sources.licensed_provider import LicensedProviderAdapter, ProviderMapping
from asli_core.sources.mock import MockAdapter, MockProduct
from asli_core.sources.redis_bucket import RedisTokenBucket
from asli_core.sources.runner import InMemoryTokenBucket, RateLimiter

log = logging.getLogger(__name__)


async def mock_products(session: AsyncSession) -> list[MockProduct]:
    rows = (await session.execute(select(Product).where(Product.is_golden))).scalars()
    return [
        MockProduct(
            product_id=p.id,
            title=f"{p.brand} {p.name}",
            pack_desc=compact_quantity(p.net_qty, p.unit, p.pack_count).split()[0],
            ean=p.ean,
            search_text=p.search_text,
        )
        for p in rows
    ]


async def build_adapters(session: AsyncSession, settings: Settings) -> dict[str, DataSourceAdapter]:
    adapters: dict[str, DataSourceAdapter] = {}
    if settings.environment != "production":
        adapters["mock"] = MockAdapter(await mock_products(session))
    if (
        settings.provider_base_url
        and settings.provider_api_key
        and await is_enabled(session, "licensed_adapter")
    ):
        mapping_path = Path(settings.provider_mapping_path)
        if mapping_path.exists():
            adapters["licensed_provider"] = LicensedProviderAdapter(
                settings.provider_base_url,
                settings.provider_api_key,
                ProviderMapping.load(mapping_path),
            )
        else:
            log.warning("licensed provider configured but mapping file %s missing", mapping_path)
    return adapters


async def build_runner(
    sessionmaker: async_sessionmaker[AsyncSession],
    settings: Settings,
    redis: Any | None = None,
) -> AdapterRunner:
    async with sessionmaker() as session:
        adapters = await build_adapters(session, settings)
    limiter: RateLimiter = RedisTokenBucket(redis) if redis is not None else InMemoryTokenBucket()
    return AdapterRunner(
        adapters,
        db_flags_loader(sessionmaker),
        limiter,
        environment=settings.environment,
    )
