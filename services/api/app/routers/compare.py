"""POST /v1/compare and GET /v1/quotes/{id}."""

from datetime import datetime, time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.compare.service import CompareRequest, load_quote, resolve_items, run_compare
from app.config import get_settings
from app.db.session import get_session
from app.flags import is_enabled
from app.jobs import JobQueue, get_job_queue
from app.ratelimit import check_rate_limit
from app.redis_client import get_redis
from app.routers.me import user_memberships
from app.users import CurrentUser

router = APIRouter(tags=["compare"])


class CompareItem(BaseModel):
    product_id: str
    qty: int = Field(ge=1, le=99)


class Conditions(BaseModel):
    rain: bool | None = None


class CompareIn(BaseModel):
    cart_id: str | None = None
    items: list[CompareItem] | None = Field(default=None, max_length=60)
    pincode: str = Field(pattern=r"^[1-9][0-9]{5}$")
    local_time: str | None = Field(
        default=None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$", description="HH:MM, IST"
    )
    conditions: Conditions | None = None
    include_split: bool = True

    @model_validator(mode="after")
    def _one_source(self) -> "CompareIn":
        if (self.cart_id is None) == (self.items is None):
            raise ValueError("send exactly one of cart_id or items")
        return self


class QuoteFeeLine(BaseModel):
    platform_id: str
    fee_id: str
    label: str
    min: int
    expected: int
    max: int
    assumed: bool
    reason: str


class AccuracyBadge(BaseModel):
    verified: bool
    pct_within_10: float | None
    n: int


class MissingItem(BaseModel):
    product_id: str
    title: str


class SubstitutedItem(BaseModel):
    product_id: str
    title: str
    platform_id: str
    substitute_product_id: str | None
    substitute_title: str | None
    substitute_unit_price_paise: int | None = None
    substitute_unit_basis: str | None = None


class OptionLine(BaseModel):
    """An item to add in one app; a substitute is a similar item, never identical."""

    platform_id: str
    product_id: str
    title: str
    qty: int
    unit_price_paise: int = Field(description="price of one pack")
    line_total_paise: int
    substitute_product_id: str | None = None
    substitute_title: str | None = None
    substitute_unit_price_paise: int | None = None
    substitute_unit_basis: str | None = None


class OptionOut(BaseModel):
    option_id: str
    kind: str
    platforms: list[str]
    rank: int | None = Field(description="null when the option is excluded")
    excluded_reason: str | None
    subtotal_paise: int
    fee_lines: list[QuoteFeeLine]
    missing_penalty_paise: int
    total_min: int
    total_expected: int
    total_max: int
    confidence: float
    accuracy_badge: AccuracyBadge
    last_observed_at: datetime | None
    missing: list[MissingItem]
    substituted: list[SubstitutedItem]
    assignment: dict[str, list[str]]
    lines: list[OptionLine] = Field(default_factory=list)
    nudges: list[str]
    explanation: list[str]
    rule_versions: list[str]


class SponsoredProduct(BaseModel):
    id: str
    brand: str
    name: str
    variant: str | None
    net_qty: float
    unit: str
    pack_count: int
    category: str


class SponsoredCard(BaseModel):
    placement_id: str
    slot: Literal["search_top", "substitute_suggestion"]
    label: str
    brand: str
    product: SponsoredProduct


class QuoteOut(BaseModel):
    quote_id: str
    generated_at: datetime
    pincode: str
    local_time: str | None
    options: list[OptionOut]
    explanation: list[str]
    rule_versions: list[str]
    disclaimer: str
    affiliate_disclosure: str
    sponsored: list[SponsoredCard] = Field(
        default=[], description="Labelled sponsorships. Never part of the ranked options."
    )


async def rate_limit_compare(
    user_id: CurrentUser, redis: Annotated[Redis, Depends(get_redis)]
) -> str:
    await check_rate_limit(redis, "compare", user_id, get_settings().compare_rate_limit_per_min)
    return user_id


@router.post("/compare", response_model=QuoteOut)
async def compare_cart(
    body: CompareIn,
    user_id: Annotated[str, Depends(rate_limit_compare)],
    session: Annotated[AsyncSession, Depends(get_session)],
    redis: Annotated[Redis, Depends(get_redis)],
    queue: Annotated[JobQueue, Depends(get_job_queue)],
) -> dict[str, Any]:
    items = await resolve_items(
        session,
        user_id,
        body.cart_id,
        [(i.product_id, i.qty) for i in body.items] if body.items is not None else None,
    )
    local = None
    if body.local_time:
        h, m = (int(x) for x in body.local_time.split(":"))
        local = time(h, m)
    req = CompareRequest(
        items=items,
        pincode=body.pincode,
        local_time=local,
        rain=body.conditions.rain if body.conditions else None,
        include_split=body.include_split and await is_enabled(session, "split_optimiser"),
        cart_id=body.cart_id,
    )
    memberships = await user_memberships(session, user_id)
    return await run_compare(session, redis, queue, user_id, req, memberships)


@router.get("/quotes/{quote_id}", response_model=QuoteOut)
async def get_quote(
    quote_id: str, user_id: CurrentUser, session: Annotated[AsyncSession, Depends(get_session)]
) -> dict[str, Any]:
    return await load_quote(session, user_id, quote_id)
