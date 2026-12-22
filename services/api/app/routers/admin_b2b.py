"""Admin: B2B organisations and API keys (plaintext key shown once)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal, get_args

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AdminOnly, Editor
from app.b2b.keys import hash_key, key_prefix, new_key
from app.b2b.plans import PLANS, limits_dict
from app.db.models import AuditLog, B2BApiKey, B2BOrg, B2BUsage
from app.db.session import get_session
from app.errors import ApiError

router = APIRouter(prefix="/admin/b2b", tags=["admin"])
Session = Annotated[AsyncSession, Depends(get_session)]
Plan = Literal["pilot", "growth", "enterprise"]
Scope = Literal["prices", "availability", "fee_index", "watchlists", "exports"]
assert set(PLANS) == {"pilot", "growth", "enterprise"}


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    plan: Plan = "pilot"


@router.get("/orgs")
async def list_orgs(_: Editor, session: Session) -> dict[str, Any]:
    since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    usage = dict(
        (
            await session.execute(
                select(B2BUsage.org_id, func.count())
                .where(B2BUsage.ts >= since)
                .group_by(B2BUsage.org_id)
            )
        ).all()
    )
    orgs = list(await session.scalars(select(B2BOrg).order_by(B2BOrg.name)))
    keys = list(await session.scalars(select(B2BApiKey).order_by(B2BApiKey.created_at)))
    return {
        "orgs": [
            {
                "id": str(o.id),
                "name": o.name,
                "plan": o.plan,
                "limits": limits_dict(o.plan),
                "requests_today": int(usage.get(o.id, 0)),
                "keys": [
                    {
                        "id": str(k.id),
                        "prefix": k.key_prefix,
                        "scopes": list(k.scopes),
                        "rate_limit_per_min": k.rate_limit_per_min,
                        "revoked": k.revoked_at is not None,
                    }
                    for k in keys
                    if k.org_id == o.id
                ],
            }
            for o in orgs
        ]
    }


@router.post("/orgs", status_code=201)
async def create_org(body: OrgIn, actor: AdminOnly, session: Session) -> dict[str, Any]:
    org = B2BOrg(name=body.name, plan=body.plan)
    session.add(org)
    await session.flush()
    session.add(
        AuditLog(
            actor=actor,
            action="b2b_org.create",
            entity="b2b_orgs",
            entity_id=str(org.id),
            diff=body.model_dump(),
        )
    )
    await session.commit()
    return {"id": str(org.id), "name": org.name, "plan": org.plan}


class KeyIn(BaseModel):
    scopes: list[Scope] = Field(default_factory=lambda: list(get_args(Scope)))
    rate_limit_per_min: int = Field(default=60, ge=1, le=6000)


@router.post("/orgs/{org_id}/keys", status_code=201)
async def create_key(
    org_id: str, body: KeyIn, actor: AdminOnly, session: Session
) -> dict[str, Any]:
    org = await session.get(B2BOrg, org_id)
    if org is None:
        raise ApiError(404, "not_found", "organisation not found")
    plain = new_key()
    key = B2BApiKey(
        org_id=org.id,
        key_hash=hash_key(plain),
        key_prefix=key_prefix(plain),
        scopes=sorted(set(body.scopes)),
        rate_limit_per_min=body.rate_limit_per_min,
    )
    session.add(key)
    await session.flush()
    session.add(
        AuditLog(
            actor=actor,
            action="b2b_key.create",
            entity="b2b_api_keys",
            entity_id=str(key.id),
            diff={"org_id": str(org.id), "prefix": key.key_prefix, "scopes": key.scopes},
        )
    )
    await session.commit()
    return {
        "id": str(key.id),
        "api_key": plain,
        "prefix": key.key_prefix,
        "note": "Copy this key now. It is stored hashed and cannot be shown again.",
    }


@router.post("/keys/{key_id}/revoke")
async def revoke_key(key_id: str, actor: AdminOnly, session: Session) -> dict[str, Any]:
    key = await session.get(B2BApiKey, key_id)
    if key is None:
        raise ApiError(404, "not_found", "key not found")
    if key.revoked_at is None:
        key.revoked_at = datetime.now(UTC)
        session.add(
            AuditLog(
                actor=actor,
                action="b2b_key.revoke",
                entity="b2b_api_keys",
                entity_id=str(key.id),
                diff={"prefix": key.key_prefix},
            )
        )
        await session.commit()
    return {"id": str(key.id), "revoked": True}
