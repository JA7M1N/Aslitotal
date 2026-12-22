"""GET /v1/xray/{verification_id}: fee audit of the user's own checkout."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.redis_client import get_redis
from app.users import CurrentUser
from app.xray.service import build_xray

router = APIRouter(prefix="/xray", tags=["xray"])


class FeeExplanationOut(BaseModel):
    fee_type: str
    label: str
    amount_paise: int
    what_it_is: str
    avoidable: bool
    how_to_avoid: str


class AlternativeOut(BaseModel):
    platform_id: str
    total_min: int
    total_expected: int
    total_max: int
    confidence: float
    missing_count: int
    excluded_reason: str | None = None


class XrayOut(BaseModel):
    verification_id: str
    status: str
    platform_id: str | None
    parsed: dict[str, Any] | None
    consistency_ok: bool
    fees_paid_paise: int
    item_total_paise: int | None
    fee_pct_of_cart: float | None
    fee_explanations: list[FeeExplanationOut]
    avoidable_total_paise: int
    alternatives: list[AlternativeOut]
    matched_items: int
    unmatched_items: int


@router.get("/{verification_id}", response_model=XrayOut)
async def get_xray(
    verification_id: str,
    user_id: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_session)],
    redis: Annotated[Redis, Depends(get_redis)],
) -> dict[str, Any]:
    """Poll until `status` is `parsed`; until then the lists are empty."""
    return await build_xray(session, redis, user_id, verification_id)
