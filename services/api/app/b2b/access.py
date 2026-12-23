"""B2B API-key auth, per-key rate limits, daily plan caps and usage metering."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, time
from typing import Annotated

from fastapi import Depends, Header
from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.b2b.keys import hash_key
from app.b2b.plans import PlanLimits, limits_for
from app.db.models import B2BApiKey, B2BOrg, B2BUsage
from app.db.session import get_session
from app.errors import ApiError
from app.flags import is_enabled
from app.ratelimit import check_rate_limit
from app.redis_client import get_redis

SCOPES = ("prices", "availability", "fee_index", "watchlists", "exports")


@dataclass
class B2BCaller:
    org_id: str
    org_name: str
    plan: str
    limits: PlanLimits
    key_id: str
    scopes: list[str]

    def require(self, scope: str) -> None:
        if self.scopes and scope not in self.scopes:
            raise ApiError(403, "scope_missing", f"this key lacks the {scope!r} scope")


async def b2b_caller(
    session: Annotated[AsyncSession, Depends(get_session)],
    redis: Annotated[Redis, Depends(get_redis)],
    x_api_key: Annotated[str | None, Header()] = None,
) -> B2BCaller:
    if not await is_enabled(session, "b2b_api"):
        raise ApiError(503, "b2b_disabled", "the B2B API is temporarily unavailable")
    if not x_api_key:
        raise ApiError(401, "missing_api_key", "send your key in the X-API-Key header")
    row = (
        await session.execute(
            select(B2BApiKey, B2BOrg)
            .join(B2BOrg, B2BOrg.id == B2BApiKey.org_id)
            .where(B2BApiKey.key_hash == hash_key(x_api_key), B2BApiKey.revoked_at.is_(None))
        )
    ).first()
    if row is None:
        raise ApiError(401, "invalid_api_key", "unknown or revoked API key")
    key, org = row
    await check_rate_limit(redis, "b2b", str(key.id), key.rate_limit_per_min)
    limits = limits_for(org.plan)
    today = datetime.combine(datetime.now(UTC).date(), time(0), UTC)
    used = await session.scalar(
        select(func.count())
        .select_from(B2BUsage)
        .where(B2BUsage.org_id == org.id, B2BUsage.ts >= today)
    )
    if (used or 0) >= limits.requests_per_day:
        raise ApiError(
            429, "plan_limit", f"daily request limit of {limits.requests_per_day} reached"
        )
    return B2BCaller(
        org_id=str(org.id),
        org_name=org.name,
        plan=org.plan,
        limits=limits,
        key_id=str(key.id),
        scopes=list(key.scopes),
    )


Caller = Annotated[B2BCaller, Depends(b2b_caller)]


async def meter(
    session: AsyncSession, caller: B2BCaller, endpoint: str, rows: int, status: int = 200
) -> None:
    session.add(
        B2BUsage(
            org_id=caller.org_id,
            api_key_id=caller.key_id,
            endpoint=endpoint,
            status=status,
            rows_returned=rows,
        )
    )
    await session.commit()
