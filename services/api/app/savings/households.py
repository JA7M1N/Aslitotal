"""Households: an owner invites members by a share link; members' ledgers roll up."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Household, HouseholdInvite, HouseholdMember, SavingsLedger
from app.errors import ApiError

INVITE_TTL = timedelta(days=7)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def household_of(session: AsyncSession, user_id: str) -> Household | None:
    return await session.scalar(
        select(Household)
        .join(HouseholdMember, HouseholdMember.household_id == Household.id)
        .where(HouseholdMember.user_id == user_id)
    )


async def member_ids(session: AsyncSession, household_id: str) -> list[str]:
    rows = await session.scalars(
        select(HouseholdMember.user_id).where(HouseholdMember.household_id == household_id)
    )
    return [str(u) for u in rows]


async def _attach_ledger(session: AsyncSession, user_id: str, household_id: str | None) -> None:
    await session.execute(
        update(SavingsLedger)
        .where(SavingsLedger.user_id == user_id)
        .values(household_id=household_id)
    )


async def create_household(session: AsyncSession, user_id: str, name: str) -> Household:
    if await household_of(session, user_id) is not None:
        raise ApiError(409, "already_in_household", "you are already in a household")
    h = Household(owner_user_id=user_id, name=name.strip()[:120] or "Home", plan="free")
    session.add(h)
    await session.flush()
    session.add(HouseholdMember(household_id=h.id, user_id=user_id, role="owner"))
    await _attach_ledger(session, user_id, h.id)
    await session.flush()
    return h


async def create_invite(
    session: AsyncSession, user_id: str, household_id: str, now: datetime | None = None
) -> tuple[str, datetime]:
    member = await session.get(HouseholdMember, (household_id, user_id))
    if member is None:
        raise ApiError(404, "not_found", "household not found")
    now = now or datetime.now(UTC)
    token = secrets.token_urlsafe(24)
    expires = now + INVITE_TTL
    session.add(
        HouseholdInvite(
            household_id=household_id,
            token_hash=_hash(token),
            created_by=user_id,
            expires_at=expires,
        )
    )
    await session.flush()
    return token, expires


async def join_household(
    session: AsyncSession, user_id: str, token: str, now: datetime | None = None
) -> Household:
    now = now or datetime.now(UTC)
    invite = await session.scalar(
        select(HouseholdInvite).where(HouseholdInvite.token_hash == _hash(token)).with_for_update()
    )
    if invite is None or invite.used_at is not None or invite.expires_at < now:
        raise ApiError(410, "invite_invalid", "this invite link has expired or was already used")
    current = await household_of(session, user_id)
    if current is not None:
        if current.id == invite.household_id:
            return current
        raise ApiError(409, "already_in_household", "leave your current household first")
    session.add(HouseholdMember(household_id=invite.household_id, user_id=user_id, role="member"))
    invite.used_by = user_id
    invite.used_at = now
    await _attach_ledger(session, user_id, invite.household_id)
    await session.flush()
    h = await session.get(Household, invite.household_id)
    assert h is not None
    return h
