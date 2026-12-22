"""Saved carts (items, name, is_regular) owned by the signed-in or device user."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compare.service import product_title
from app.db.models import Cart, CartItem, Pincode, Product
from app.db.session import get_session
from app.errors import ApiError
from app.users import CurrentUser

router = APIRouter(tags=["carts"])

PINCODE = r"^[1-9][0-9]{5}$"
MAX_ITEMS = 60


class ItemIn(BaseModel):
    product_id: str
    qty: int = Field(ge=1, le=99)


class CartIn(BaseModel):
    pincode: str = Field(pattern=PINCODE)
    name: str | None = Field(default=None, max_length=120)
    is_regular: bool = False
    items: list[ItemIn] = Field(default_factory=list, max_length=MAX_ITEMS)


class CartPatch(BaseModel):
    pincode: str | None = Field(default=None, pattern=PINCODE)
    name: str | None = Field(default=None, max_length=120)
    is_regular: bool | None = None
    items: list[ItemIn] | None = Field(default=None, max_length=MAX_ITEMS)


class ItemOut(BaseModel):
    product_id: str
    qty: int
    title: str


class CartOut(BaseModel):
    id: str
    pincode: str
    name: str | None
    is_regular: bool
    created_at: datetime
    items: list[ItemOut]


async def _items(session: AsyncSession, cart_id: str) -> list[ItemOut]:
    rows = (
        await session.execute(
            select(CartItem, Product)
            .join(Product, Product.id == CartItem.product_id)
            .where(CartItem.cart_id == cart_id)
            .order_by(Product.brand, Product.name, Product.id)
        )
    ).all()
    return [ItemOut(product_id=str(p.id), qty=ci.qty, title=product_title(p)) for ci, p in rows]


async def _out(session: AsyncSession, cart: Cart) -> CartOut:
    return CartOut(
        id=str(cart.id),
        pincode=cart.pincode,
        name=cart.name,
        is_regular=cart.is_regular,
        created_at=cart.created_at,
        items=await _items(session, str(cart.id)),
    )


async def _check_pincode(session: AsyncSession, pincode: str) -> None:
    if await session.get(Pincode, pincode) is None:
        raise ApiError(404, "unknown_pincode", f"pincode {pincode} is not supported yet")


async def _validated(session: AsyncSession, items: list[ItemIn]) -> dict[str, int]:
    """Merge duplicate lines and check every product exists (before anything is written)."""
    merged: dict[str, int] = {}
    for it in items:
        merged[it.product_id] = min(99, merged.get(it.product_id, 0) + it.qty)
    if merged:
        found = set(
            (await session.execute(select(Product.id).where(Product.id.in_(list(merged)))))
            .scalars()
            .all()
        )
        unknown = sorted(set(merged) - {str(x) for x in found})
        if unknown:
            raise ApiError(422, "unknown_product", f"unknown product ids: {', '.join(unknown)}")
    return merged


async def _set_items(session: AsyncSession, cart_id: str, merged: dict[str, int]) -> None:
    await session.execute(delete(CartItem).where(CartItem.cart_id == cart_id))
    for pid, qty in merged.items():
        session.add(CartItem(cart_id=cart_id, product_id=pid, qty=qty))
    await session.flush()


async def get_owned_cart(session: AsyncSession, user_id: str, cart_id: str) -> Cart:
    cart = await session.scalar(select(Cart).where(Cart.id == cart_id, Cart.user_id == user_id))
    if cart is None:
        raise ApiError(404, "not_found", "cart not found")
    return cart


@router.post("/carts", response_model=CartOut, status_code=201)
async def create_cart(
    body: CartIn, user_id: CurrentUser, session: Annotated[AsyncSession, Depends(get_session)]
) -> CartOut:
    await _check_pincode(session, body.pincode)
    merged = await _validated(session, body.items)
    cart = Cart(user_id=user_id, pincode=body.pincode, name=body.name, is_regular=body.is_regular)
    session.add(cart)
    await session.flush()
    await _set_items(session, str(cart.id), merged)
    out = await _out(session, cart)
    await session.commit()
    return out


@router.get("/carts", response_model=list[CartOut])
async def list_carts(
    user_id: CurrentUser, session: Annotated[AsyncSession, Depends(get_session)]
) -> list[CartOut]:
    carts = (
        await session.execute(
            select(Cart).where(Cart.user_id == user_id).order_by(Cart.created_at.desc(), Cart.id)
        )
    ).scalars()
    return [await _out(session, c) for c in carts]


@router.patch("/carts/{cart_id}", response_model=CartOut)
async def update_cart(
    cart_id: str,
    body: CartPatch,
    user_id: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CartOut:
    cart = await get_owned_cart(session, user_id, cart_id)
    merged = await _validated(session, body.items) if body.items is not None else None
    fields = body.model_fields_set
    if body.pincode is not None:
        await _check_pincode(session, body.pincode)
        cart.pincode = body.pincode
    if "name" in fields:
        cart.name = body.name
    if body.is_regular is not None:
        cart.is_regular = body.is_regular
    if merged is not None:
        await _set_items(session, str(cart.id), merged)
    await session.flush()
    out = await _out(session, cart)
    await session.commit()
    return out


@router.delete("/carts/{cart_id}", status_code=204)
async def delete_cart(
    cart_id: str, user_id: CurrentUser, session: Annotated[AsyncSession, Depends(get_session)]
) -> Response:
    cart = await get_owned_cart(session, user_id, cart_id)
    await session.delete(cart)
    await session.commit()
    return Response(status_code=204)
