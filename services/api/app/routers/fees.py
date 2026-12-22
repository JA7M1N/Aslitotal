"""Fee rules: admin draft/publish/list, drift alerts, and a public fee estimate."""

from datetime import UTC, datetime, time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import require_admin
from app.db.models import FeeDriftAlert, FeeRuleSet, Pincode
from app.db.session import get_session
from app.errors import ApiError
from app.fees.store import PublishError, create_draft, get_active_rule_set, publish
from app.redis_client import get_redis
from asli_core.domain import FeeRuleStatus, PlatformId
from asli_core.fees import FeeContext, InvalidConfig, compute_fees

router = APIRouter(tags=["fees"])
Session = Annotated[AsyncSession, Depends(get_session)]
Admin = Annotated[str, Depends(require_admin)]


class RuleSetOut(BaseModel):
    id: str
    platform_id: PlatformId
    version: str
    scope_city: str
    scope_pincodes: list[str]
    status: FeeRuleStatus
    effective_from: datetime
    effective_to: datetime | None
    author: str
    source_note: str | None


def _out(r: FeeRuleSet) -> RuleSetOut:
    return RuleSetOut(
        id=str(r.id),
        platform_id=r.platform_id,
        version=r.version,
        scope_city=r.scope_city,
        scope_pincodes=list(r.scope_pincodes),
        status=r.status,
        effective_from=r.effective_from,
        effective_to=r.effective_to,
        author=r.author,
        source_note=r.source_note,
    )


@router.get("/admin/fee-rules", response_model=list[RuleSetOut])
async def list_rule_sets(
    session: Session, _: Admin, platform: PlatformId | None = None
) -> list[RuleSetOut]:
    stmt = select(FeeRuleSet).order_by(FeeRuleSet.platform_id, FeeRuleSet.effective_from.desc())
    if platform:
        stmt = stmt.where(FeeRuleSet.platform_id == platform)
    return [_out(r) for r in (await session.scalars(stmt)).all()]


@router.get("/admin/fee-rules/{rule_set_id}")
async def get_rule_set(rule_set_id: str, session: Session, _: Admin) -> dict[str, Any]:
    r = await session.get(FeeRuleSet, rule_set_id)
    if r is None:
        raise ApiError(404, "not_found", "rule set not found")
    return {**_out(r).model_dump(mode="json"), "config": r.config}


@router.post("/admin/fee-rules", status_code=201, response_model=RuleSetOut)
async def create_rule_set(body: dict[str, Any], session: Session, actor: Admin) -> RuleSetOut:
    """Create a draft from a config document (validated against fee_rules.schema.json)."""
    try:
        row = await create_draft(session, body, author=actor)
    except InvalidConfig as e:
        raise ApiError(422, "invalid_fee_config", str(e)) from e
    except PublishError as e:
        raise ApiError(409, "version_exists", str(e)) from e
    await session.commit()
    return _out(row)


@router.post("/admin/fee-rules/{rule_set_id}/publish", response_model=RuleSetOut)
async def publish_rule_set(rule_set_id: str, session: Session, actor: Admin) -> RuleSetOut:
    try:
        row = await publish(session, rule_set_id, actor, redis=get_redis())
    except PublishError as e:
        raise ApiError(409, "cannot_publish", str(e)) from e
    await session.commit()
    return _out(row)


class DriftAlertOut(BaseModel):
    id: str
    platform_id: PlatformId
    city: str
    fee_type: str
    sample_count: int
    outside_count: int
    example_ids: list[str]
    rule_set_version: str | None
    created_at: datetime


@router.get("/admin/fee-drift-alerts", response_model=list[DriftAlertOut])
async def drift_alerts(session: Session, _: Admin) -> list[DriftAlertOut]:
    rows = (
        await session.scalars(
            select(FeeDriftAlert)
            .where(FeeDriftAlert.resolved_at.is_(None))
            .order_by(FeeDriftAlert.created_at.desc())
        )
    ).all()
    return [
        DriftAlertOut(
            id=str(a.id),
            platform_id=a.platform_id,
            city=a.city,
            fee_type=a.fee_type,
            sample_count=a.sample_count,
            outside_count=a.outside_count,
            example_ids=list(a.example_ids),
            rule_set_version=a.rule_set_version,
            created_at=a.created_at,
        )
        for a in rows
    ]


class FeeLineOut(BaseModel):
    fee_id: str
    label: str
    category: str
    min: int
    expected: int
    max: int
    reason: str
    assumed: bool


class FeeEstimateOut(BaseModel):
    platform_id: PlatformId
    rule_set_version: str
    rule_set_id: str | None
    lines: list[FeeLineOut]
    total_min: int
    total_expected: int
    total_max: int
    meets_min_order: bool
    min_order_paise: int
    threshold_gap_paise: dict[str, int]
    pickup_available: bool


@router.get("/fees/estimate", response_model=FeeEstimateOut)
async def estimate(
    session: Session,
    platform: PlatformId,
    pincode: Annotated[str, Query(pattern=r"^[1-9][0-9]{5}$")],
    subtotal_paise: Annotated[int, Query(ge=0)],
    local_time: Annotated[str | None, Query(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")] = None,
    conditions: Annotated[list[str], Query()] = [],  # noqa: B006
    conditions_unknown: bool = True,
    memberships: Annotated[list[str], Query()] = [],  # noqa: B006
    user_flags: Annotated[list[str], Query()] = [],  # noqa: B006
) -> FeeEstimateOut:
    pin = await session.get(Pincode, pincode)
    if pin is None:
        raise ApiError(404, "unknown_pincode", "pincode not found")
    now = datetime.now(UTC)
    if local_time:
        h, m = local_time.split(":")
        t = time(int(h), int(m))
    else:
        from zoneinfo import ZoneInfo

        t = now.astimezone(ZoneInfo("Asia/Kolkata")).time().replace(second=0, microsecond=0)
    rs = await get_active_rule_set(session, platform, pincode, pin.city, now, redis=get_redis())
    if rs is None:
        raise ApiError(404, "no_fee_rules", "no active fee rules for this platform and pincode")
    ctx = FeeContext(
        platform_id=platform,
        pincode=pincode,
        city=pin.city,
        local_time=t,
        conditions=frozenset(conditions),
        conditions_unknown=conditions_unknown and not conditions,
        memberships=frozenset(memberships),
        user_flags=frozenset(user_flags),
    )
    res = compute_fees(rs, subtotal_paise, ctx)
    return FeeEstimateOut(
        platform_id=platform,
        rule_set_version=res.rule_set_version,
        rule_set_id=res.rule_set_id,
        lines=[FeeLineOut(**line.__dict__) for line in res.lines],
        total_min=res.total_min,
        total_expected=res.total_expected,
        total_max=res.total_max,
        meets_min_order=res.meets_min_order,
        min_order_paise=res.min_order_paise,
        threshold_gap_paise=res.threshold_gap_paise,
        pickup_available=res.pickup_available,
    )
