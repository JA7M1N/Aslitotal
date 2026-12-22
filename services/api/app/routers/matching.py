"""Matching endpoints: admin review queue and decisions, user wrong-match reports."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_admin
from app.db.models import PlatformListing, Product
from app.db.session import get_session
from app.errors import ApiError
from app.matching.service import decide, report_wrong_match
from app.users import CurrentUser
from asli_core.domain import MatchStatus, PlatformId

router = APIRouter(tags=["matching"])
Session = Annotated[AsyncSession, Depends(get_session)]


class ProposedProduct(BaseModel):
    id: str
    brand: str
    name: str
    variant: str | None
    net_qty: float
    unit: str
    pack_count: int


class ReviewItem(BaseModel):
    listing_id: str
    platform_id: PlatformId
    platform_title: str
    pack_desc: str | None
    match_score: float | None
    proposed: ProposedProduct | None


class ReviewPage(BaseModel):
    items: list[ReviewItem]
    total: int
    page: int
    page_size: int


class DecideIn(BaseModel):
    action: Literal["confirm", "reject", "reassign"]
    product_id: str | None = None


class DecideOut(BaseModel):
    listing_id: str
    match_status: MatchStatus
    product_id: str | None


class ReportIn(BaseModel):
    listing_id: str | None = None
    product_id: str | None = None
    platform_id: PlatformId
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _one_target(self) -> "ReportIn":
        if bool(self.listing_id) == bool(self.product_id):
            raise ValueError("give exactly one of listing_id or product_id")
        return self


class ReportOut(BaseModel):
    moved_to_review: int


@router.get(
    "/admin/matching/review", response_model=ReviewPage, dependencies=[Depends(require_admin)]
)
async def review_queue(
    session: Session,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    platform: PlatformId | None = None,
) -> ReviewPage:
    conds = [PlatformListing.match_status == MatchStatus.REVIEW]
    if platform:
        conds.append(PlatformListing.platform_id == platform)
    total = await session.scalar(select(func.count()).select_from(PlatformListing).where(*conds))
    rows = (
        await session.execute(
            select(PlatformListing, Product)
            .outerjoin(Product, Product.id == PlatformListing.product_id)
            .where(*conds)
            .order_by(PlatformListing.match_score.desc().nulls_last(), PlatformListing.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    items = [
        ReviewItem(
            listing_id=str(li.id),
            platform_id=li.platform_id,
            platform_title=li.platform_title,
            pack_desc=li.pack_desc,
            match_score=li.match_score,
            proposed=ProposedProduct(
                id=str(p.id),
                brand=p.brand,
                name=p.name,
                variant=p.variant,
                net_qty=float(p.net_qty),
                unit=p.unit.value,
                pack_count=p.pack_count,
            )
            if p is not None
            else None,
        )
        for li, p in rows
    ]
    return ReviewPage(items=items, total=total or 0, page=page, page_size=page_size)


@router.post("/admin/matching/{listing_id}/decide", response_model=DecideOut)
async def decide_listing(
    listing_id: str,
    body: DecideIn,
    session: Session,
    actor: Annotated[str, Depends(require_admin)],
) -> DecideOut:
    try:
        li = await decide(session, listing_id, body.action, body.product_id, actor)
    except ValueError as e:
        raise ApiError(422, "invalid_decision", str(e)) from e
    if li is None:
        raise ApiError(404, "not_found", "listing not found")
    await session.commit()
    return DecideOut(
        listing_id=str(li.id),
        match_status=li.match_status,
        product_id=str(li.product_id) if li.product_id else None,
    )


@router.post("/matching/report", response_model=ReportOut)
async def report(body: ReportIn, user_id: CurrentUser, session: Session) -> ReportOut:
    moved = await report_wrong_match(
        session, body.platform_id, body.listing_id, body.product_id, body.reason, user_id
    )
    await session.commit()
    return ReportOut(moved_to_review=moved)
