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
from app.privacy.consent_texts import load_texts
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


class ConsentTextOut(BaseModel):
    purpose: ConsentPurpose
    version: str
    title: str
    body_md: str


@router.get("/texts", response_model=list[ConsentTextOut])
async def consent_texts() -> list[ConsentTextOut]:
    """Current versioned consent texts (docs/consent/*.md). Each purpose is a separate opt-in."""
    return [
        ConsentTextOut(purpose=t.purpose, version=t.version, title=t.title, body_md=t.body_md)
        for t in load_texts().values()
    ]


async def latest_consents(session: AsyncSession, user_id: str) -> list[ConsentOut]:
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


@router.get("", response_model=list[ConsentOut])
async def list_consents(user_id: CurrentUser, session: Session) -> list[ConsentOut]:
    return await latest_consents(session, user_id)
