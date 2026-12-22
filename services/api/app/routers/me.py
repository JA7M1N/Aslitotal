"""The current user's settings: memberships."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import UserMembership
from app.db.session import get_session
from app.errors import ApiError
from app.users import CurrentUser
from asli_core.domain import Membership, PlatformId

router = APIRouter(prefix="/me", tags=["me"])

# The platform each named membership applies to.
DEFAULT_PLATFORM: dict[Membership, PlatformId] = {
    Membership.ZEPTO_CLUB: PlatformId.ZEPTO,
    Membership.SWIGGY_ONE: PlatformId.INSTAMART,
    Membership.AMAZON_PRIME: PlatformId.AMAZON_NOW,
}


class MembershipItem(BaseModel):
    membership: Membership
    platform_id: PlatformId | None = None
    active: bool = True

    @model_validator(mode="after")
    def _platform(self) -> "MembershipItem":
        if self.platform_id is None:
            default = DEFAULT_PLATFORM.get(self.membership)
            if default is None:
                raise ValueError("platform_id is required for membership 'other'")
            self.platform_id = default
        return self


class MembershipsIn(BaseModel):
    memberships: list[MembershipItem] = Field(max_length=16)


class MembershipsOut(BaseModel):
    memberships: list[MembershipItem]


async def user_memberships(session: AsyncSession, user_id: str) -> frozenset[str]:
    rows = (
        await session.execute(
            select(UserMembership.membership).where(
                UserMembership.user_id == user_id, UserMembership.active
            )
        )
    ).scalars()
    return frozenset(m.value for m in rows)


async def _list(session: AsyncSession, user_id: str) -> MembershipsOut:
    rows = (
        await session.execute(
            select(UserMembership)
            .where(UserMembership.user_id == user_id)
            .order_by(UserMembership.platform_id, UserMembership.membership)
        )
    ).scalars()
    return MembershipsOut(
        memberships=[
            MembershipItem(membership=r.membership, platform_id=r.platform_id, active=r.active)
            for r in rows
        ]
    )


@router.get("/memberships", response_model=MembershipsOut)
async def get_memberships(
    user_id: CurrentUser, session: Annotated[AsyncSession, Depends(get_session)]
) -> MembershipsOut:
    return await _list(session, user_id)


@router.put("/memberships", response_model=MembershipsOut)
async def put_memberships(
    body: MembershipsIn,
    user_id: CurrentUser,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MembershipsOut:
    """Replace the user's memberships with this list (an empty list clears them)."""
    seen: set[tuple[PlatformId, Membership]] = set()
    for m in body.memberships:
        assert m.platform_id is not None
        key = (m.platform_id, m.membership)
        if key in seen:
            raise ApiError(422, "duplicate_membership", f"{m.membership.value} listed twice")
        seen.add(key)
    await session.execute(delete(UserMembership).where(UserMembership.user_id == user_id))
    for m in body.memberships:
        assert m.platform_id is not None
        session.add(
            UserMembership(
                user_id=user_id, platform_id=m.platform_id, membership=m.membership, active=m.active
            )
        )
    await session.flush()
    out = await _list(session, user_id)
    await session.commit()
    return out
