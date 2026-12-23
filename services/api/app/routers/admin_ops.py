"""Admin: feature flags and the ops status that drives alerts."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AdminOnly, Editor
from app.db.models import AuditLog, FeatureFlag
from app.db.session import get_session
from app.errors import ApiError
from app.flags import DEFAULTS, DESCRIPTIONS, all_flags, env_default
from app.ops import evaluate
from app.redis_client import get_redis

router = APIRouter(prefix="/admin", tags=["admin"])
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("/flags")
async def list_flags(_: Editor, session: Session) -> dict[str, Any]:
    current = await all_flags(session)
    return {
        "flags": [
            {
                "key": k,
                "enabled": current[k],
                "default": env_default(k),
                "description": DESCRIPTIONS[k],
            }
            for k in DEFAULTS
        ]
    }


class FlagIn(BaseModel):
    enabled: bool


@router.put("/flags/{key}")
async def set_flag(key: str, body: FlagIn, actor: AdminOnly, session: Session) -> dict[str, Any]:
    if key not in DEFAULTS:
        raise ApiError(404, "not_found", f"unknown flag {key!r}")
    row = await session.get(FeatureFlag, key)
    before = row.enabled if row else env_default(key)
    if row is None:
        session.add(FeatureFlag(key=key, enabled=body.enabled, updated_by=actor))
    else:
        row.enabled = body.enabled
        row.updated_by = actor
    session.add(
        AuditLog(
            actor=actor,
            action="feature_flag.set",
            entity="feature_flags",
            entity_id=key,
            diff={"before": before, "after": body.enabled},
        )
    )
    await session.commit()
    return {"key": key, "enabled": body.enabled}


@router.get("/ops")
async def ops_status(
    _: Editor, session: Session, redis: Annotated[Redis, Depends(get_redis)]
) -> dict[str, Any]:
    return (await evaluate(session, redis)).as_dict()
