"""POST /v1/affiliate/click: record a click-out and return the link to open."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate.links import new_click_ref, outbound_link
from app.db.models import AffiliateClick, Platform, Quote, QuoteOption
from app.db.session import get_session
from app.errors import ApiError
from app.users import CurrentUser
from asli_core.domain import PlatformId

router = APIRouter(prefix="/affiliate", tags=["affiliate"])


class ClickIn(BaseModel):
    quote_option_id: str
    platform_id: PlatformId


class ClickOut(BaseModel):
    url: str
    click_ref: str


@router.post("/click", response_model=ClickOut)
async def click(
    body: ClickIn, user_id: CurrentUser, session: Annotated[AsyncSession, Depends(get_session)]
) -> ClickOut:
    option = await session.scalar(
        select(QuoteOption)
        .join(Quote, Quote.id == QuoteOption.quote_id)
        .where(QuoteOption.id == body.quote_option_id, Quote.user_id == user_id)
    )
    if option is None:
        raise ApiError(404, "not_found", "quote option not found")
    if body.platform_id.value not in option.platforms:
        raise ApiError(422, "platform_not_in_option", "this option does not use that platform")
    platform = await session.get(Platform, body.platform_id)
    if platform is None or not platform.active:
        raise ApiError(404, "not_found", "platform not available")
    ref = new_click_ref()
    url, network = outbound_link(platform, ref)
    session.add(
        AffiliateClick(
            user_id=user_id,
            quote_option_id=option.id,
            platform_id=body.platform_id,
            network=network,
            click_ref=ref,
        )
    )
    await session.commit()
    return ClickOut(url=url, click_ref=ref)
