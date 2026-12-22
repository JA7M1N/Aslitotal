"""Admin: affiliate programmes, conversion CSV import, revenue report, sponsored placements."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate.conversions import import_csv, revenue_report
from app.affiliate.networks import NETWORKS, PostbackError, registry
from app.affiliate.sponsored import MAX_PER_SLOT
from app.auth import AdminOnly, Editor
from app.config import get_settings
from app.db.models import AffiliateProgram, AuditLog, Platform, Product, SponsoredPlacement
from app.db.session import get_session
from app.errors import ApiError
from asli_core.domain import PlatformId

router = APIRouter(prefix="/admin", tags=["admin"])
Session = Annotated[AsyncSession, Depends(get_session)]


# --- programmes --------------------------------------------------------------------------


class ProgramIn(BaseModel):
    network: Literal["cuelinks", "earnkaro"]
    active: bool
    payout_notes: str | None = Field(default=None, max_length=1000)
    last_checked: date | None = None


class ProgramOut(ProgramIn):
    platform_id: PlatformId
    network_configured: bool
    updated_by: str
    updated_at: datetime


def _program_out(p: AffiliateProgram) -> ProgramOut:
    nets = registry(get_settings())
    return ProgramOut(
        platform_id=p.platform_id,
        network=p.network,  # type: ignore[arg-type]
        active=p.active,
        payout_notes=p.payout_notes,
        last_checked=p.last_checked,
        network_configured=nets[p.network].configured if p.network in nets else False,
        updated_by=p.updated_by,
        updated_at=p.updated_at,
    )


@router.get("/affiliate/programs", response_model=list[ProgramOut])
async def list_programs(session: Session, _: Editor) -> list[ProgramOut]:
    rows = await session.scalars(select(AffiliateProgram).order_by(AffiliateProgram.platform_id))
    return [_program_out(p) for p in rows]


@router.put("/affiliate/programs/{platform_id}", response_model=ProgramOut)
async def put_program(
    platform_id: PlatformId, body: ProgramIn, session: Session, actor: AdminOnly
) -> ProgramOut:
    if await session.get(Platform, platform_id) is None:
        raise ApiError(404, "not_found", "unknown platform")
    p = await session.get(AffiliateProgram, platform_id)
    before = _program_out(p).model_dump(mode="json") if p is not None else None
    if p is None:
        p = AffiliateProgram(platform_id=platform_id, updated_by=actor, **body.model_dump())
        session.add(p)
    else:
        for k, v in body.model_dump().items():
            setattr(p, k, v)
        p.updated_by = actor
        p.updated_at = datetime.now().astimezone()
    platform = await session.get(Platform, platform_id)
    if platform is not None:  # kept in step for readers of platforms
        platform.affiliate_network = body.network if body.active else None
    await session.flush()
    await session.refresh(p)
    session.add(
        AuditLog(
            actor=actor,
            action="affiliate_program.update",
            entity="affiliate_programs",
            entity_id=platform_id.value,
            diff={"before": before, "after": body.model_dump(mode="json")},
        )
    )
    await session.commit()
    return _program_out(p)


# --- conversions + report ----------------------------------------------------------------


@router.post("/affiliate/conversions/import")
async def import_conversions(
    request: Request,
    session: Session,
    actor: AdminOnly,
    network: Annotated[str, Query()],
) -> dict[str, Any]:
    """Body: the network's conversion export as CSV (text/csv), columns as in postbacks."""
    if network not in NETWORKS:
        raise ApiError(404, "unknown_network", f"unknown network {network!r}")
    raw = await request.body()
    if len(raw) > 5_000_000:
        raise ApiError(413, "too_large", "CSV larger than 5 MB; split it")
    try:
        rep = await import_csv(session, registry(get_settings())[network], raw.decode("utf-8-sig"))
    except PostbackError as e:
        raise ApiError(422, "bad_csv", str(e)) from e
    session.add(
        AuditLog(
            actor=actor,
            action="affiliate_conversions.import",
            entity="affiliate_conversions",
            entity_id=None,
            diff={"network": network, "rows": rep.rows, "inserted": rep.inserted},
        )
    )
    await session.commit()
    return {
        "rows": rep.rows,
        "inserted": rep.inserted,
        "updated": rep.updated,
        "skipped": rep.skipped[:100],
    }


@router.get("/affiliate/report")
async def affiliate_report(
    session: Session, _: Editor, months: Annotated[int, Query(ge=1, le=24)] = 6
) -> dict[str, Any]:
    rows = await revenue_report(session, months)
    return {
        "months": months,
        "rows": rows,
        "totals": {
            k: sum(r[k] for r in rows)
            for k in ("clicks", "conversions", "revenue_paise", "pending_paise")
        },
    }


# --- sponsored placements ----------------------------------------------------------------


class PlacementIn(BaseModel):
    brand: str = Field(min_length=1, max_length=120)
    product_id: str
    slot: Literal["search_top", "substitute_suggestion"]
    label_text: str = Field(default="Sponsored", min_length=1, max_length=60)
    starts_at: datetime
    ends_at: datetime
    active: bool = True

    @model_validator(mode="after")
    def _check(self) -> PlacementIn:
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        if "sponsored" not in self.label_text.lower():
            raise ValueError('label_text must contain the word "Sponsored"')
        return self


class PlacementPatch(BaseModel):
    active: bool | None = None
    ends_at: datetime | None = None
    label_text: str | None = Field(default=None, min_length=1, max_length=60)


class PlacementOut(PlacementIn):
    id: str


def _placement_out(sp: SponsoredPlacement) -> PlacementOut:
    return PlacementOut(
        id=str(sp.id),
        brand=sp.brand,
        product_id=str(sp.product_id),
        slot=sp.slot,  # type: ignore[arg-type]
        label_text=sp.label_text,
        starts_at=sp.starts_at,
        ends_at=sp.ends_at,
        active=sp.active,
    )


async def _check_slot_free(
    session: AsyncSession,
    slot: str,
    starts_at: datetime,
    ends_at: datetime,
    active: bool,
    exclude_id: str | None = None,
) -> None:
    """At most MAX_PER_SLOT active placements may overlap in time in one slot.

    Checked before anything is written, so a refused request leaves no trace.
    """
    if not active:
        return
    conds = [
        SponsoredPlacement.slot == slot,
        SponsoredPlacement.active.is_(True),
        and_(SponsoredPlacement.starts_at < ends_at, SponsoredPlacement.ends_at > starts_at),
    ]
    if exclude_id is not None:
        conds.append(SponsoredPlacement.id != exclude_id)
    clash = await session.scalar(select(SponsoredPlacement.id).where(*conds))
    if clash is not None and MAX_PER_SLOT == 1:
        raise ApiError(409, "slot_taken", f"another active {slot} placement overlaps these dates")


@router.get("/sponsored", response_model=list[PlacementOut])
async def list_placements(session: Session, _: Editor) -> list[PlacementOut]:
    rows = await session.scalars(
        select(SponsoredPlacement).order_by(SponsoredPlacement.starts_at.desc())
    )
    return [_placement_out(sp) for sp in rows]


@router.post("/sponsored", status_code=201, response_model=PlacementOut)
async def create_placement(body: PlacementIn, session: Session, actor: AdminOnly) -> PlacementOut:
    if await session.get(Product, body.product_id) is None:
        raise ApiError(404, "not_found", "unknown product")
    await _check_slot_free(session, body.slot, body.starts_at, body.ends_at, body.active)
    sp = SponsoredPlacement(**body.model_dump())
    session.add(sp)
    await session.flush()
    session.add(
        AuditLog(
            actor=actor,
            action="sponsored.create",
            entity="sponsored_placements",
            entity_id=str(sp.id),
            diff=body.model_dump(mode="json"),
        )
    )
    await session.commit()
    return _placement_out(sp)


@router.patch("/sponsored/{placement_id}", response_model=PlacementOut)
async def update_placement(
    placement_id: str, body: PlacementPatch, session: Session, actor: AdminOnly
) -> PlacementOut:
    sp = await session.get(SponsoredPlacement, placement_id)
    if sp is None:
        raise ApiError(404, "not_found", "placement not found")
    changes = body.model_dump(exclude_none=True)
    if "label_text" in changes and "sponsored" not in changes["label_text"].lower():
        raise ApiError(422, "label_required", 'label_text must contain the word "Sponsored"')
    if "ends_at" in changes and changes["ends_at"] <= sp.starts_at:
        raise ApiError(422, "bad_window", "ends_at must be after starts_at")
    await _check_slot_free(
        session,
        sp.slot,
        sp.starts_at,
        changes.get("ends_at", sp.ends_at),
        changes.get("active", sp.active),
        exclude_id=str(sp.id),
    )
    for k, v in changes.items():
        setattr(sp, k, v)
    await session.flush()
    session.add(
        AuditLog(
            actor=actor,
            action="sponsored.update",
            entity="sponsored_placements",
            entity_id=str(sp.id),
            diff={k: str(v) for k, v in changes.items()},
        )
    )
    await session.commit()
    return _placement_out(sp)
