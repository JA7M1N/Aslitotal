"""Affiliate click-outs and network postbacks."""

from typing import Annotated
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate.conversions import store_conversion
from app.affiliate.links import new_click_ref, outbound_link
from app.affiliate.networks import NETWORKS, PostbackError, registry
from app.config import get_settings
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
    url, network = await outbound_link(session, platform, ref)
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


class PostbackOut(BaseModel):
    conversion_id: str
    duplicate: bool
    known_click: bool


MAX_POSTBACK_BYTES = 16_384


async def _params(request: Request, raw: bytes) -> dict[str, str]:
    params = {k.lower(): v for k, v in request.query_params.items()}
    ctype = request.headers.get("content-type", "")
    if raw and "application/json" in ctype:
        import json

        try:
            body = json.loads(raw)
        except ValueError as e:
            raise ApiError(400, "bad_postback", "body is not JSON") from e
        if not isinstance(body, dict):
            raise ApiError(400, "bad_postback", "JSON body must be an object")
        params.update({str(k).lower(): str(v) for k, v in body.items() if v is not None})
    elif raw:
        params.update({k.lower(): v for k, v in parse_qsl(raw.decode("utf-8", "replace"))})
    return params


@router.api_route("/postback/{network}", methods=["GET", "POST"], response_model=PostbackOut)
async def postback(
    network: str, request: Request, session: Annotated[AsyncSession, Depends(get_session)]
) -> PostbackOut:
    """Server-to-server conversion callback. Authenticated by shared secret or HMAC."""
    if network not in NETWORKS:
        raise ApiError(404, "unknown_network", f"unknown network {network!r}")
    net = registry(get_settings())[network]
    raw = await request.body()
    if len(raw) > MAX_POSTBACK_BYTES:
        raise ApiError(413, "too_large", "postback body too large")
    params = await _params(request, raw)
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        net.verify(raw, params, headers)
        conv = net.parse_postback(params)
    except PostbackError as e:
        code = 401 if "signature" in str(e) or "configured" in str(e) else 422
        raise ApiError(code, "bad_postback", str(e)) from e
    if conv is None:
        raise ApiError(422, "bad_postback", "missing sub_id or transaction id")
    res = await store_conversion(session, network, conv)
    await session.commit()
    return PostbackOut(
        conversion_id=res.conversion_id, duplicate=res.duplicate, known_click=res.known_click
    )
