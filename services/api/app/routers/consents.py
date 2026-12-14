"""Consent records (append-only; the latest record per purpose wins)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Consent
from app.db.session import get_session
from app.users import CurrentUser
from asli_core.domain import ConsentPurpose

router = APIRouter(prefix="/consents", tags=["consents"])
Session = Annotated[AsyncSession, Depends(get_session)]


class ConsentIn(BaseModel):
    purpose: ConsentPurpose
    version: str = Field(min_length=1, max_length=32)
    granted: bool


class ConsentOut(ConsentIn):
    ts: datetime


@router.post("", status_code=201, response_model=ConsentOut)
async def record_consent(body: ConsentIn, user_id: CurrentUser, session: Session) -> ConsentOut:
    row = Consent(user_id=user_id, purpose=body.purpose, version=body.version, granted=body.granted)
    session.add(row)
    await session.commit()
    return ConsentOut(purpose=row.purpose, version=row.version, granted=row.granted, ts=row.ts)


@router.get("", response_model=list[ConsentOut])
async def list_consents(user_id: CurrentUser, session: Session) -> list[ConsentOut]:
    rows = (
        await session.scalars(
            select(Consent)
            .where(Consent.user_id == user_id)
            .order_by(Consent.purpose, Consent.ts.desc(), Consent.id.desc())
            .ext(distinct_on(Consent.purpose))
        )
    ).all()
    return [
        ConsentOut(purpose=r.purpose, version=r.version, granted=r.granted, ts=r.ts) for r in rows
    ]
