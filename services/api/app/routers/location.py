"""Location endpoints: resolve coordinates to a pincode, pincode details, coverage upserts."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_admin
from app.db.models import Pincode
from app.db.session import get_session
from app.errors import ApiError
from app.location.coverage import record_coverage
from app.location.service import pincode_details, resolve_nearest
from asli_core.domain import CoverageStatus, PlatformId

router = APIRouter(prefix="/location", tags=["location"])
Session = Annotated[AsyncSession, Depends(get_session)]
PincodeStr = Annotated[str, Path(pattern=r"^[1-9][0-9]{5}$")]


class ResolveResponse(BaseModel):
    pincode: str
    city: str
    cluster_id: str | None
    distance_km: float


class PlatformCoverageOut(BaseModel):
    platform_id: PlatformId
    status: CoverageStatus
    observed_at: datetime | None
    source: str | None


class PincodeDetails(BaseModel):
    pincode: str
    city: str
    state: str
    cluster_id: str | None
    platforms: list[PlatformCoverageOut]


class CoverageRow(BaseModel):
    platform_id: PlatformId
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    status: CoverageStatus
    source: str = Field(default="admin", max_length=32)
    observed_at: datetime | None = None


class CoverageUpsert(BaseModel):
    rows: list[CoverageRow] = Field(min_length=1, max_length=5000)


class CoverageUpsertResult(BaseModel):
    upserted: int


@router.get("/resolve", response_model=ResolveResponse)
async def resolve(
    session: Session,
    lat: Annotated[float, Query(ge=-90, le=90)],
    lng: Annotated[float, Query(ge=-180, le=180)],
) -> ResolveResponse:
    found = await resolve_nearest(session, lat, lng)
    if found is None:
        raise ApiError(404, "no_pincode_nearby", "No known pincode within 100 km")
    return ResolveResponse(**found)


@router.get("/pincodes/{pincode}", response_model=PincodeDetails)
async def get_pincode(session: Session, pincode: PincodeStr) -> PincodeDetails:
    details = await pincode_details(session, pincode)
    if details is None:
        raise ApiError(404, "pincode_not_found", f"Unknown pincode {pincode}")
    return PincodeDetails(**details)


@router.post(
    "/coverage",
    response_model=CoverageUpsertResult,
    dependencies=[Depends(require_admin)],
)
async def upsert_coverage(session: Session, body: CoverageUpsert) -> CoverageUpsertResult:
    pins = {r.pincode for r in body.rows}
    known = set(
        (await session.execute(select(Pincode.pincode).where(Pincode.pincode.in_(pins)))).scalars()
    )
    unknown = sorted(pins - known)
    if unknown:
        raise ApiError(422, "unknown_pincodes", f"Unknown pincodes: {', '.join(unknown[:20])}")
    for r in body.rows:
        await record_coverage(session, r.platform_id, r.pincode, r.status, r.source, r.observed_at)
    await session.commit()
    return CoverageUpsertResult(upserted=len(body.rows))
