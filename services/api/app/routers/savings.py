"""Price alerts, push tokens, households and the savings summary."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.compare.service import product_title
from app.config import get_settings
from app.db.models import Alert, Pincode, Product, PushToken
from app.db.session import get_session
from app.errors import ApiError
from app.savings.households import (
    create_household,
    create_invite,
    household_of,
    join_household,
    member_ids,
)
from app.savings.report import savings_summary
from app.users import CurrentUser

router = APIRouter(tags=["savings"])
Session = Annotated[AsyncSession, Depends(get_session)]
MAX_ALERTS = 50


class AlertIn(BaseModel):
    product_id: str
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    target_price_paise: int | None = Field(default=None, gt=0)
    target_unit_price_paise: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _one_target(self) -> "AlertIn":
        if (self.target_price_paise is None) == (self.target_unit_price_paise is None):
            raise ValueError("send exactly one of target_price_paise or target_unit_price_paise")
        return self


class AlertOut(BaseModel):
    id: str
    product_id: str
    product_title: str
    pincode: str
    target_price_paise: int | None
    target_unit_price_paise: int | None
    active: bool
    condition_met: bool
    last_notified_at: datetime | None


class PushTokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=255, pattern=r"^(Exponent|Expo)PushToken\[.+\]$")
    platform: Literal["android", "ios"] = "android"


class HouseholdIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class HouseholdOut(BaseModel):
    id: str
    name: str
    members: int
    is_owner: bool


class InviteOut(BaseModel):
    token: str
    url: str
    expires_at: datetime


class JoinIn(BaseModel):
    token: str = Field(min_length=16, max_length=64)


class FeeTypeAmount(BaseModel):
    fee_type: str
    amount_paise: int


class SavingsMonth(BaseModel):
    month: str
    fees_paid_paise: int
    avoidable_fees_paise: int
    savings_paise: int
    checkouts: int
    top_fee_types: list[FeeTypeAmount]


class HouseholdRef(BaseModel):
    id: str
    name: str
    members: int


class SavingsOut(BaseModel):
    scope: Literal["user", "household"]
    household: HouseholdRef | None
    months: list[SavingsMonth]
    method_url: str


def _alert_out(a: Alert, p: Product) -> AlertOut:
    return AlertOut(
        id=str(a.id),
        product_id=str(a.product_id),
        product_title=product_title(p),
        pincode=a.pincode,
        target_price_paise=a.target_price_paise,
        target_unit_price_paise=a.target_unit_price_paise,
        active=a.active,
        condition_met=a.condition_met,
        last_notified_at=a.last_notified_at,
    )


@router.post("/alerts", status_code=201, response_model=AlertOut)
async def create_alert(body: AlertIn, user_id: CurrentUser, session: Session) -> AlertOut:
    product = await session.get(Product, body.product_id)
    if product is None:
        raise ApiError(404, "unknown_product", "product not found")
    if await session.get(Pincode, body.pincode) is None:
        raise ApiError(404, "unknown_pincode", "pincode not found")
    count = len(
        list(await session.scalars(select(Alert.id).where(Alert.user_id == user_id, Alert.active)))
    )
    if count >= MAX_ALERTS:
        raise ApiError(409, "too_many_alerts", f"at most {MAX_ALERTS} active alerts")
    a = Alert(user_id=user_id, **body.model_dump())
    session.add(a)
    await session.commit()
    return _alert_out(a, product)


@router.get("/alerts", response_model=list[AlertOut])
async def list_alerts(user_id: CurrentUser, session: Session) -> list[AlertOut]:
    rows = await session.execute(
        select(Alert, Product)
        .join(Product, Product.id == Alert.product_id)
        .where(Alert.user_id == user_id, Alert.active)
        .order_by(Alert.created_at)
    )
    return [_alert_out(a, p) for a, p in rows.all()]


@router.delete("/alerts/{alert_id}", status_code=204)
async def delete_alert(alert_id: str, user_id: CurrentUser, session: Session) -> Response:
    res = await session.execute(delete(Alert).where(Alert.id == alert_id, Alert.user_id == user_id))
    if not res.rowcount:  # type: ignore[attr-defined]
        raise ApiError(404, "not_found", "alert not found")
    await session.commit()
    return Response(status_code=204)


@router.post("/me/push-tokens", status_code=204)
async def register_push_token(
    body: PushTokenIn, user_id: CurrentUser, session: Session
) -> Response:
    # A device token moves to whoever is signed in on that device now.
    await session.execute(
        insert(PushToken)
        .values(user_id=user_id, token=body.token, platform=body.platform)
        .on_conflict_do_update(
            index_elements=["token"], set_={"user_id": user_id, "platform": body.platform}
        )
    )
    await session.commit()
    return Response(status_code=204)


async def _household_out(session: AsyncSession, user_id: str) -> HouseholdOut | None:
    h = await household_of(session, user_id)
    if h is None:
        return None
    return HouseholdOut(
        id=str(h.id),
        name=h.name,
        members=len(await member_ids(session, h.id)),
        is_owner=str(h.owner_user_id) == user_id,
    )


@router.post("/households", status_code=201, response_model=HouseholdOut)
async def new_household(body: HouseholdIn, user_id: CurrentUser, session: Session) -> HouseholdOut:
    await create_household(session, user_id, body.name)
    await session.commit()
    out = await _household_out(session, user_id)
    assert out is not None
    return out


@router.get("/households/mine", response_model=HouseholdOut | None)
async def my_household(user_id: CurrentUser, session: Session) -> HouseholdOut | None:
    return await _household_out(session, user_id)


@router.post("/households/{household_id}/invite", status_code=201, response_model=InviteOut)
async def invite(household_id: str, user_id: CurrentUser, session: Session) -> InviteOut:
    token, expires = await create_invite(session, user_id, household_id)
    await session.commit()
    return InviteOut(
        token=token, url=f"{get_settings().invite_base_url}?token={token}", expires_at=expires
    )


@router.post("/households/join", response_model=HouseholdOut)
async def join(body: JoinIn, user_id: CurrentUser, session: Session) -> HouseholdOut:
    await join_household(session, user_id, body.token)
    await session.commit()
    out = await _household_out(session, user_id)
    assert out is not None
    return out


@router.get("/savings", response_model=SavingsOut)
async def savings(
    user_id: CurrentUser, session: Session, months: Annotated[int, Query(ge=1, le=24)] = 6
) -> SavingsOut:
    return SavingsOut.model_validate(await savings_summary(session, user_id, months))
