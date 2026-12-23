"""Feature flags: code default, overridden by env FLAG_<NAME>=0|1, overridden by the DB row.

Admins change flags at runtime from the admin console (PUT /v1/admin/flags/{key}); env values let
a deploy set the starting state without a DB write.
"""

from __future__ import annotations

import os
from typing import Final

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FeatureFlag

DEFAULTS: Final[dict[str, bool]] = {
    "split_optimiser": True,  # 2-app split recommendations in compare
    "llm_fallback": False,  # LLM re-parse of screenshots that fail the consistency check
    "licensed_adapter": True,  # licensed price provider adapter (still gated by compliance flags)
    "b2b_api": True,  # /b2b/v1 endpoints
}
DESCRIPTIONS: Final[dict[str, str]] = {
    "split_optimiser": "Recommend 2-app splits in comparisons",
    "llm_fallback": "Use the LLM to re-read screenshots the rule parser could not reconcile",
    "licensed_adapter": "Fetch prices from the licensed data provider",
    "b2b_api": "Serve the B2B price-intelligence API",
}


def env_default(key: str) -> bool:
    raw = os.environ.get(f"FLAG_{key.upper()}")
    if raw is None:
        return DEFAULTS[key]
    return raw.strip().lower() in {"1", "true", "yes", "on"}


async def all_flags(session: AsyncSession) -> dict[str, bool]:
    rows = dict((await session.execute(select(FeatureFlag.key, FeatureFlag.enabled))).all())
    return {k: bool(rows[k]) if k in rows else env_default(k) for k in DEFAULTS}


async def is_enabled(session: AsyncSession, key: str) -> bool:
    if key not in DEFAULTS:
        raise KeyError(key)
    row = await session.scalar(select(FeatureFlag.enabled).where(FeatureFlag.key == key))
    return env_default(key) if row is None else bool(row)
