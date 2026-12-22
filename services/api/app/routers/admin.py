"""Admin console API: login, fee-rule drafts/simulate/rollback, drift helper, parse review,
data sources, KPIs and the audit log. Every route needs an admin JWT (scope "admin")."""

import copy
import statistics
from datetime import UTC, datetime, time
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.kpis import compute_kpis
from app.admin.service import login
from app.auth import AdminOnly, Editor, Principal
from app.db.models import (
    AuditLog,
    DataSourceFlags,
    FeeDriftAlert,
    FeeObservation,
    FeeRuleSet,
    Verification,
)
from app.db.session import get_session
from app.errors import ApiError
from app.fees.store import (
    PublishError,
    active_for_scope,
    create_draft,
    next_version,
    rollback,
    to_rule_set,
)
from app.jobs import JobQueue, get_job_queue
from app.ratelimit import check_rate_limit
from app.redis_client import get_redis
from app.routers.fees import RuleSetOut, _out
from asli_core.domain import FeeRuleStatus, PlatformId, VerificationStatus
from asli_core.fees import FeeContext, InvalidConfig, compute_fees
from asli_core.sources.runner import kill_switch_from_env

router = APIRouter(prefix="/admin", tags=["admin"])
Session = Annotated[AsyncSession, Depends(get_session)]
Queue = Annotated[JobQueue, Depends(get_job_queue)]
IST = ZoneInfo("Asia/Kolkata")


# --- auth -------------------------------------------------------------------------------


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)
    totp: str = Field(pattern=r"^[0-9]{6}$")


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    email: str
    role: Literal["admin", "editor"]


class MeOut(BaseModel):
    id: str
    email: str
    role: Literal["admin", "editor"]


@router.post("/auth/login", response_model=LoginOut)
async def admin_login(body: LoginIn, session: Session) -> LoginOut:
    await check_rate_limit(get_redis(), "admin-login", body.email.strip().lower(), 5)
    token, who = await login(session, body.email, body.password, body.totp)
    await session.commit()
    return LoginOut(access_token=token, email=who.email, role=who.role)


@router.get("/me", response_model=MeOut)
async def admin_me(admin: Principal) -> MeOut:
    return MeOut(id=admin.id, email=admin.email, role=admin.role)


# --- fee rules ----------------------------------------------------------------------------


class DraftIn(BaseModel):
    config: dict[str, Any]
    source_note: str | None = Field(default=None, max_length=500)


class SimulateIn(BaseModel):
    subtotal_paise: int = Field(ge=0, le=10_000_000)
    local_time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$", default="13:00")
    conditions: list[str] = []
    conditions_unknown: bool = False
    memberships: list[str] = []
    user_flags: list[str] = []
    pincode: str = "000000"
    city: str = "*"


def _simulate(row: FeeRuleSet, body: SimulateIn) -> dict[str, Any]:
    h, m = body.local_time.split(":")
    ctx = FeeContext(
        platform_id=row.platform_id,
        pincode=body.pincode,
        city=body.city,
        local_time=time(int(h), int(m)),
        conditions=frozenset(body.conditions),
        conditions_unknown=body.conditions_unknown and not body.conditions,
        memberships=frozenset(body.memberships),
        user_flags=frozenset(body.user_flags),
    )
    res = compute_fees(to_rule_set(row), body.subtotal_paise, ctx)
    return {
        "rule_set_id": str(row.id),
        "version": row.version,
        "status": row.status.value,
        "lines": [line.__dict__ for line in res.lines],
        "total_min": res.total_min,
        "total_expected": res.total_expected,
        "total_max": res.total_max,
        "meets_min_order": res.meets_min_order,
        "min_order_paise": res.min_order_paise,
        "threshold_gap_paise": res.threshold_gap_paise,
    }


@router.post("/fee-rules/drafts", status_code=201, response_model=RuleSetOut)
async def new_draft(body: DraftIn, session: Session, actor: Editor) -> RuleSetOut:
    try:
        row = await create_draft(session, body.config, author=actor, source_note=body.source_note)
    except InvalidConfig as e:
        raise ApiError(422, "invalid_fee_config", str(e)) from e
    except PublishError as e:
        raise ApiError(409, "version_exists", str(e)) from e
    session.add(
        AuditLog(
            actor=actor,
            action="fee_rules.draft",
            entity="fee_rule_set",
            entity_id=str(row.id),
            diff={"platform": row.platform_id.value, "version": row.version},
        )
    )
    await session.commit()
    return _out(row)


@router.post("/fee-rules/{rule_set_id}/simulate")
async def simulate(
    rule_set_id: str, body: SimulateIn, session: Session, _: Editor
) -> dict[str, Any]:
    """compute_fees for this set and, side by side, the active set it would replace."""
    row = await session.get(FeeRuleSet, rule_set_id)
    if row is None:
        raise ApiError(404, "not_found", "rule set not found")
    active = await active_for_scope(session, row)
    return {
        "candidate": _simulate(row, body),
        "active": _simulate(active, body) if active is not None and active.id != row.id else None,
    }


@router.post("/fee-rules/{rule_set_id}/rollback", response_model=RuleSetOut)
async def rollback_rule_set(rule_set_id: str, session: Session, actor: Editor) -> RuleSetOut:
    try:
        row = await rollback(session, rule_set_id, actor, redis=get_redis())
    except PublishError as e:
        raise ApiError(409, "cannot_rollback", str(e)) from e
    await session.commit()
    return _out(row)


# --- drift alerts --------------------------------------------------------------------------


@router.get("/fee-drift-alerts/{alert_id}")
async def drift_alert_detail(alert_id: str, session: Session, _: Editor) -> dict[str, Any]:
    """The alert, its example observations, and a pre-filled draft config to start from."""
    a = await session.get(FeeDriftAlert, alert_id)
    if a is None:
        raise ApiError(404, "not_found", "drift alert not found")
    obs = list(
        await session.scalars(
            select(FeeObservation).where(FeeObservation.id.in_(list(a.example_ids)))
        )
    )
    amounts = [o.amount_paise for o in obs if o.amount_paise > 0]
    suggested = int(statistics.median(amounts)) if amounts else None
    active = await session.scalar(
        select(FeeRuleSet)
        .where(FeeRuleSet.platform_id == a.platform_id, FeeRuleSet.status == FeeRuleStatus.ACTIVE)
        .order_by((FeeRuleSet.scope_city == a.city).desc(), FeeRuleSet.effective_from.desc())
        .limit(1)
    )
    draft: dict[str, Any] | None = None
    if active is not None and suggested is not None:
        draft = copy.deepcopy(active.config)
        versions = set(
            await session.scalars(
                select(FeeRuleSet.version).where(FeeRuleSet.platform_id == a.platform_id)
            )
        )
        now = datetime.now(UTC)
        draft["version"] = next_version(versions, now)
        draft["effective_from"] = now.astimezone(IST).isoformat(timespec="seconds")
        draft["source"] = f"Drift alert {a.id}: median of {len(amounts)} observed checkouts"
        for fee in draft.get("fees", []):
            if fee.get("category") != a.fee_type:
                continue
            if "amount_paise" in fee:
                fee["amount_paise"] = suggested
            elif "range_paise" in fee:
                fee["range_paise"] = [min(amounts), max(amounts)]
    return {
        "id": str(a.id),
        "platform_id": a.platform_id.value,
        "city": a.city,
        "fee_type": a.fee_type,
        "sample_count": a.sample_count,
        "outside_count": a.outside_count,
        "rule_set_version": a.rule_set_version,
        "observations": [
            {
                "id": str(o.id),
                "pincode": o.pincode,
                "amount_paise": o.amount_paise,
                "cart_subtotal_paise": o.cart_subtotal_paise,
                "observed_local_time": o.observed_local_time,
                "condition_tags": list(o.condition_tags),
                "observed_at": o.observed_at.isoformat(),
            }
            for o in obs
        ],
        "suggested_amount_paise": suggested,
        "suggested_draft": draft,
    }


# --- parse review queue --------------------------------------------------------------------


class ParseReviewItem(BaseModel):
    verification_id: str
    platform_id: PlatformId | None
    pincode: str | None
    parse_confidence: float | None
    lines: list[str]
    parsed: dict[str, Any] | None
    created_at: datetime


class ParseDecisionIn(BaseModel):
    action: Literal["approve", "reject"]
    platform_id: PlatformId | None = None  # set when approving with a corrected platform


@router.get("/verifications/review", response_model=list[ParseReviewItem])
async def parse_review(
    session: Session, _: Editor, limit: Annotated[int, Query(ge=1, le=100)] = 25
) -> list[ParseReviewItem]:
    rows = await session.scalars(
        select(Verification)
        .where(Verification.needs_review, Verification.status == VerificationStatus.PARSED)
        .order_by(Verification.created_at)
        .limit(limit)
    )
    return [
        ParseReviewItem(
            verification_id=str(v.id),
            platform_id=v.platform_id,
            pincode=v.pincode,
            parse_confidence=v.parse_confidence,
            lines=[b.get("text", "") for b in (v.raw_blocks or [])],  # already redacted
            parsed=v.parsed,
            created_at=v.created_at,
        )
        for v in rows
    ]


@router.post("/verifications/{verification_id}/decide")
async def decide_parse(
    verification_id: str, body: ParseDecisionIn, session: Session, queue: Queue, actor: Editor
) -> dict[str, str]:
    v = await session.get(Verification, verification_id, with_for_update=True)
    if v is None or not v.needs_review:
        raise ApiError(404, "not_found", "verification not in the review queue")
    if body.action == "reject":
        v.status = VerificationStatus.REJECTED
        v.needs_review = False
        v.raw_blocks = None
    else:
        # Re-parse with the reviewer's platform; facts are written if it now adds up.
        if body.platform_id is not None:
            v.platform_id = body.platform_id
        v.status = VerificationStatus.PENDING
        v.needs_review = False
    session.add(
        AuditLog(
            actor=actor,
            action=f"verification.{body.action}",
            entity="verification",
            entity_id=str(v.id),
            diff={"platform_id": body.platform_id.value if body.platform_id else None},
        )
    )
    await session.commit()
    if body.action == "approve":
        await queue.enqueue("parse_verification", str(v.id))
    return {"verification_id": str(v.id), "status": v.status.value}


# --- data sources ------------------------------------------------------------------------


class SourceFlagsOut(BaseModel):
    adapter_id: str
    tos_reviewed: bool
    legal_opinion_ref: str | None
    max_rps: float
    allowed_uses: list[str]
    enabled: bool
    updated_by: str
    updated_at: datetime


class SourceFlagsIn(BaseModel):
    tos_reviewed: bool | None = None
    enabled: bool | None = None
    max_rps: float | None = Field(default=None, gt=0, le=50)
    allowed_uses: list[Literal["consumer", "b2b"]] | None = None
    legal_opinion_ref: str | None = Field(default=None, max_length=500)


class SourcesOut(BaseModel):
    kill_switch: bool
    sources: list[SourceFlagsOut]


def _flags_out(r: DataSourceFlags) -> SourceFlagsOut:
    return SourceFlagsOut(
        adapter_id=r.adapter_id,
        tos_reviewed=r.tos_reviewed,
        legal_opinion_ref=r.legal_opinion_ref,
        max_rps=r.max_rps,
        allowed_uses=list(r.allowed_uses),
        enabled=r.enabled,
        updated_by=r.updated_by,
        updated_at=r.updated_at,
    )


@router.get("/data-sources", response_model=SourcesOut)
async def data_sources(session: Session, _: Editor) -> SourcesOut:
    rows = await session.scalars(select(DataSourceFlags).order_by(DataSourceFlags.adapter_id))
    return SourcesOut(kill_switch=kill_switch_from_env(), sources=[_flags_out(r) for r in rows])


@router.patch("/data-sources/{adapter_id}", response_model=SourceFlagsOut)
async def update_data_source(
    adapter_id: str, body: SourceFlagsIn, session: Session, admin: Principal
) -> SourceFlagsOut:
    row = await session.get(DataSourceFlags, adapter_id, with_for_update=True)
    if row is None:
        raise ApiError(404, "not_found", "unknown adapter")
    compliance = body.tos_reviewed is not None or body.enabled is not None
    if compliance and admin.role != "admin":
        raise ApiError(403, "forbidden", "changing tos_reviewed or enabled needs the admin role")
    if compliance and not (body.legal_opinion_ref or "").strip():
        raise ApiError(
            422, "legal_opinion_required", "give a legal_opinion_ref for this compliance change"
        )
    before = _flags_out(row).model_dump(mode="json")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(row, field, value)
    row.updated_by = admin.actor
    row.updated_at = datetime.now(UTC)
    after = _flags_out(row).model_dump(mode="json")
    session.add(
        AuditLog(
            actor=admin.actor,
            action="data_source.update",
            entity="data_source_flags",
            entity_id=adapter_id,
            diff={
                k: {"from": before[k], "to": after[k]}
                for k in after
                if before[k] != after[k] and k not in ("updated_at", "updated_by")
            },
        )
    )
    await session.commit()
    return _flags_out(row)


# --- KPIs and audit log ------------------------------------------------------------------


@router.get("/kpis")
async def kpis(session: Session, _: Editor) -> dict[str, Any]:
    return await compute_kpis(session)


class AuditOut(BaseModel):
    id: str
    actor: str
    action: str
    entity: str
    entity_id: str | None
    diff: Any
    ts: datetime


@router.get("/audit-log", response_model=list[AuditOut])
async def audit_log(
    session: Session,
    _: AdminOnly,
    entity: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[AuditOut]:
    stmt = select(AuditLog).order_by(AuditLog.ts.desc(), AuditLog.id.desc()).limit(limit)
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    return [
        AuditOut(
            id=str(r.id),
            actor=r.actor,
            action=r.action,
            entity=r.entity,
            entity_id=r.entity_id,
            diff=r.diff,
            ts=r.ts,
        )
        for r in await session.scalars(stmt)
    ]
