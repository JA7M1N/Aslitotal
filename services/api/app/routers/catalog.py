"""Catalogue endpoints: search and product details."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate import sponsored
from app.catalog.service import (
    latest_platform_prices,
    price_summary,
    search_products,
)
from app.db.models import PlatformListing, Product
from app.db.session import get_session
from app.errors import ApiError
from app.matching.service import comparable_substitutes
from app.routers.compare import SponsoredCard
from asli_core.domain import MatchStatus, PlatformId, Unit

router = APIRouter(prefix="/catalog", tags=["catalog"])
Session = Annotated[AsyncSession, Depends(get_session)]
PincodeQ = Annotated[str | None, Query(pattern=r"^[1-9][0-9]{5}$")]


class PriceRange(BaseModel):
    price_min_paise: int
    price_max_paise: int
    unit_price_min_paise: int
    unit_price_max_paise: int
    platform_count: int


class ProductSummary(BaseModel):
    id: str
    brand: str
    name: str
    variant: str | None
    net_qty: float
    unit: Unit
    pack_count: int
    category: str | None
    is_golden: bool
    unit_basis: str
    prices: PriceRange | None = None


class SearchResponse(BaseModel):
    query: str
    results: list[ProductSummary]
    sponsored: list[SponsoredCard] = Field(
        default=[], description="At most one labelled sponsorship. Never mixed into results."
    )


class ListingOut(BaseModel):
    id: str
    platform_id: PlatformId
    platform_title: str
    pack_desc: str | None
    match_status: MatchStatus


class PlatformPriceOut(BaseModel):
    platform_id: PlatformId
    listing_id: str
    price_paise: int
    mrp_paise: int | None
    in_stock: bool
    observed_at: datetime
    source: str
    confidence: float
    unit_price_paise: int


class ProductDetail(ProductSummary):
    ean: str | None
    listings: list[ListingOut]
    platform_prices: list[PlatformPriceOut]


def _basis(unit: Unit) -> str:
    return "per 1 pc" if unit is Unit.PCS else f"per 100 {unit.value}"


def _summary(p: Product) -> dict[str, object]:
    return {
        "id": p.id,
        "brand": p.brand,
        "name": p.name,
        "variant": p.variant,
        "net_qty": float(p.net_qty),
        "unit": p.unit,
        "pack_count": p.pack_count,
        "category": p.category,
        "is_golden": p.is_golden,
        "unit_basis": _basis(p.unit),
    }


@router.get("/search", response_model=SearchResponse)
async def search(
    session: Session,
    q: Annotated[str, Query(min_length=1, max_length=120)],
    pincode: PincodeQ = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SearchResponse:
    products = await search_products(session, q, limit)
    prices = await latest_platform_prices(session, products, pincode) if pincode else {}
    return SearchResponse(
        query=q,
        results=[
            ProductSummary(**_summary(p), prices=price_summary(prices.get(p.id, [])))  # type: ignore[arg-type]
            for p in products
        ],
        sponsored=await sponsored.for_search(session, products),  # type: ignore[arg-type]
    )


@router.get("/products/{product_id}", response_model=ProductDetail)
async def product_detail(
    session: Session, product_id: str, pincode: PincodeQ = None
) -> ProductDetail:
    try:
        uuid.UUID(product_id)
    except ValueError as exc:
        raise ApiError(404, "product_not_found", "Unknown product") from exc
    product = await session.get(Product, product_id)
    if product is None:
        raise ApiError(404, "product_not_found", "Unknown product")
    listings = list(
        (
            await session.execute(
                select(PlatformListing)
                .where(PlatformListing.product_id == product.id)
                .order_by(PlatformListing.platform_id, PlatformListing.id)
            )
        ).scalars()
    )
    prices = (
        (await latest_platform_prices(session, [product], pincode)).get(product.id, [])
        if pincode
        else []
    )
    return ProductDetail(
        **_summary(product),  # type: ignore[arg-type]
        prices=price_summary(prices),  # type: ignore[arg-type]
        ean=product.ean,
        listings=[
            ListingOut(
                id=li.id,
                platform_id=li.platform_id,
                platform_title=li.platform_title,
                pack_desc=li.pack_desc,
                match_status=li.match_status,
            )
            for li in listings
        ],
        platform_prices=[PlatformPriceOut(**vars(pp)) for pp in prices],
    )


class SubstituteOut(BaseModel):
    product_id: str
    brand: str
    name: str
    variant: str | None
    net_qty: float
    unit: Unit
    pack_count: int
    price_paise: int
    unit_price_paise: int
    is_identical: bool = False


@router.get("/products/{product_id}/substitutes", response_model=list[SubstituteOut])
async def product_substitutes(
    session: Session,
    product_id: str,
    platform: PlatformId,
    pincode: Annotated[str, Query(pattern=r"^[1-9][0-9]{5}$")],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[SubstituteOut]:
    """Same-category items at one platform, cheapest per 100 g/ml/pc first. Never identical."""
    try:
        uuid.UUID(product_id)
    except ValueError as exc:
        raise ApiError(404, "product_not_found", "Unknown product") from exc
    subs = await comparable_substitutes(session, product_id, platform, pincode, limit)
    return [
        SubstituteOut(
            product_id=s.product.id,
            brand=s.product.brand,
            name=s.product.name,
            variant=s.product.variant,
            net_qty=float(s.product.net_qty),
            unit=s.product.unit,
            pack_count=s.product.pack_count,
            price_paise=s.price_paise,
            unit_price_paise=s.unit_price_paise,
            is_identical=s.is_identical,
        )
        for s in subs
    ]
