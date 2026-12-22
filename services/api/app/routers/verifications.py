"""The user's own verifications, their impact, and public city-level accuracy."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accuracy.public import city_accuracy, people_near
from app.db.models import Pincode, Verification
from app.db.session import get_session
from app.errors import ApiError
from app.users import CurrentUser
from asli_core.domain import PlatformId, VerificationStatus

router = APIRouter(tags=["accuracy"])
Session = Annotated[AsyncSession, Depends(get_session)]


class MyVerification(BaseModel):
    verification_id: str
    status: VerificationStatus
    platform_id: PlatformId | None
    quote_id: str | None
    quote_link: str | None
    actual_total_paise: int | None
    error_paise: int | None
    created_at: datetime


class Impact(BaseModel):
    verification_id: str
    people_helped: int
    linked: bool


class PublicCell(BaseModel):
    n: int
    pct_within_10: float
    mae_paise: int
    bias_paise: int
    verified: bool


class PublicPlatform(PublicCell):
    platform_id: PlatformId
    time_bands: dict[str, PublicCell]


class PublicAccuracy(BaseModel):
    city: str
    window_days: int
    platforms: list[PublicPlatform]


@router.get("/me/verifications", response_model=list[MyVerification])
async def my_verifications(
    user_id: CurrentUser, session: Session, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> list[MyVerification]:
    rows = await session.scalars(
        select(Verification)
        .where(Verification.user_id == user_id)
        .order_by(Verification.created_at.desc())
        .limit(limit)
    )
    return [
        MyVerification(
            verification_id=str(v.id),
            status=v.status,
            platform_id=v.platform_id,
            quote_id=str(v.quote_id) if v.quote_id else None,
            quote_link=v.quote_link,
            actual_total_paise=v.actual_total_paise,
            error_paise=v.error_paise,
            created_at=v.created_at,
        )
        for v in rows
    ]


@router.get("/me/verifications/{verification_id}/impact", response_model=Impact)
async def verification_impact(
    verification_id: str, user_id: CurrentUser, session: Session
) -> Impact:
    v = await session.scalar(
        select(Verification).where(
            Verification.id == verification_id, Verification.user_id == user_id
        )
    )
    if v is None:
        raise ApiError(404, "not_found", "verification not found")
    cluster = (
        await session.scalar(select(Pincode.cluster_id).where(Pincode.pincode == v.pincode))
        if v.pincode
        else None
    )
    return Impact(
        verification_id=str(v.id),
        people_helped=await people_near(session, cluster),
        linked=v.quote_link == "linked",
    )


@router.get("/public/accuracy", response_model=PublicAccuracy)
async def public_accuracy(
    session: Session, city: Annotated[str, Query(min_length=2, max_length=120)]
) -> PublicAccuracy:
    """City-level aggregates only; a platform or time band with < 5 checks is left out."""
    return PublicAccuracy.model_validate(await city_accuracy(session, city))
