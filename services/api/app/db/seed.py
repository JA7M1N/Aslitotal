"""Idempotent reference-data seed: `python -m app.db.seed` (or `make seed`).

Existing rows are left untouched (ON CONFLICT DO NOTHING) so admin edits survive re-seeding.
"""

import asyncio
from dataclasses import dataclass

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DataSourceFlags, Platform
from app.db.session import get_engine, get_sessionmaker
from asli_core.domain import PlatformId


@dataclass(frozen=True)
class PlatformSeed:
    id: PlatformId
    name: str
    web_url: str


# deep_link_template is a placeholder until real deep-link formats are confirmed per platform;
# `{web_url}` means "open the platform's website/app home".
PLATFORMS: tuple[PlatformSeed, ...] = (
    PlatformSeed(PlatformId.BLINKIT, "Blinkit", "https://blinkit.com"),
    PlatformSeed(PlatformId.ZEPTO, "Zepto", "https://www.zepto.com"),
    PlatformSeed(PlatformId.INSTAMART, "Swiggy Instamart", "https://www.swiggy.com/instamart"),
    PlatformSeed(PlatformId.FLIPKART_MINUTES, "Flipkart Minutes", "https://www.flipkart.com"),
    PlatformSeed(PlatformId.BB_NOW, "BigBasket BB Now", "https://www.bigbasket.com"),
    PlatformSeed(PlatformId.AMAZON_NOW, "Amazon Now", "https://www.amazon.in"),
    PlatformSeed(PlatformId.JIOMART, "JioMart", "https://www.jiomart.com"),
    PlatformSeed(PlatformId.DMART_READY, "DMart Ready", "https://www.dmart.in"),
)

DATA_SOURCE_FLAGS: tuple[dict[str, object], ...] = (
    {
        "adapter_id": "mock",
        "tos_reviewed": True,  # internal synthetic data, no third-party terms involved
        "legal_opinion_ref": None,
        "max_rps": 100.0,
        "allowed_uses": ["consumer", "b2b"],
        "enabled": True,
        "updated_by": "seed",
    },
    {
        "adapter_id": "licensed_provider",
        "tos_reviewed": False,
        "legal_opinion_ref": None,
        "max_rps": 1.0,
        "allowed_uses": ["consumer"],
        "enabled": False,  # stays off until the provider contract is reviewed and configured
        "updated_by": "seed",
    },
)


async def seed(session: AsyncSession) -> None:
    await session.execute(
        insert(Platform)
        .values(
            [
                {
                    "id": p.id,
                    "name": p.name,
                    "web_url": p.web_url,
                    "deep_link_template": "{web_url}",
                    "affiliate_network": None,
                    "active": True,
                }
                for p in PLATFORMS
            ]
        )
        .on_conflict_do_nothing(index_elements=["id"])
    )
    await session.execute(
        insert(DataSourceFlags)
        .values(list(DATA_SOURCE_FLAGS))
        .on_conflict_do_nothing(index_elements=["adapter_id"])
    )


async def main() -> None:
    from app.fees.store import sync_configs_from_disk
    from app.redis_client import get_redis

    async with get_sessionmaker()() as session, session.begin():
        await seed(session)
        fees = await sync_configs_from_disk(session, get_redis())
    await get_engine().dispose()
    print(f"seeded {len(PLATFORMS)} platforms, {len(DATA_SOURCE_FLAGS)} data-source flags")
    print(f"fee configs published: {len(fees.published)}, already loaded: {len(fees.skipped)}")
    for err in fees.errors:
        print(f"fee config error: {err}")


if __name__ == "__main__":
    asyncio.run(main())
