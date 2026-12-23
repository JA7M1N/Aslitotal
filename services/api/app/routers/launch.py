"""City launch gating: which cities are live, and a waitlist for everyone else."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Pincode, WaitlistEntry
from app.db.session import get_session
from app.errors import ApiError
from app.users import CurrentUser

router = APIRouter(tags=["launch"])
Session = Annotated[AsyncSession, Depends(get_session)]


def is_live(city: str | None) -> bool:
    live = {c.lower() for c in get_settings().launch_cities}
    return bool(city) and (city or "").lower() in live


@router.get("/launch")
async def launch_info() -> dict[str, Any]:
    """Live cities. Outside them the app offers the waitlist and still allows Fee X-ray."""
    return {"cities": get_settings().launch_cities}


class WaitlistIn(BaseModel):
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")


@router.post("/waitlist", status_code=201)
async def join_waitlist(body: WaitlistIn, user_id: CurrentUser, session: Session) -> dict[str, Any]:
    city = await session.scalar(select(Pincode.city).where(Pincode.pincode == body.pincode))
    if city is not None and is_live(city):
        raise ApiError(409, "already_live", f"AsliTotal is already live in {city}")
    await session.execute(
        insert(WaitlistEntry)
        .values(user_id=user_id, pincode=body.pincode, city=city)
        .on_conflict_do_nothing(index_elements=["user_id", "pincode"])
    )
    await session.commit()
    return {"pincode": body.pincode, "city": city, "joined": True}
