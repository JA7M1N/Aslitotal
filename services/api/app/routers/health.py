"""Liveness/readiness endpoint."""

import logging

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from app.db.session import get_engine
from app.redis_client import get_redis

router = APIRouter(tags=["health"])
log = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    status: str
    db: bool
    redis: bool


async def check_db() -> bool:
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - health must never raise
        log.warning("health: database unreachable")
        return False


async def check_redis() -> bool:
    try:
        return bool(await get_redis().ping())
    except Exception:  # noqa: BLE001
        log.warning("health: redis unreachable")
        return False


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    db_ok = await check_db()
    redis_ok = await check_redis()
    return HealthResponse(
        status="ok" if db_ok and redis_ok else "degraded", db=db_ok, redis=redis_ok
    )
