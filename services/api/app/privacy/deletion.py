"""Account deletion (DPDP right to erasure).

Immediately on request:
- the account is marked deleted and its sign-in identity is cleared, so every access and refresh
  token stops working and the Google account / device can start afresh;
- screenshots still in storage are deleted and raw OCR text cleared;
- contributions (prices, checkouts, quotes, affiliate clicks) are detached from the user id and
  stay only as anonymous facts;
- addresses, memberships, carts, alerts, push tokens, households owned, household memberships and
  data exports are deleted; every consent is recorded as withdrawn.

`finalize_deletions` (daily) removes the remaining user row and its consent history 30 days later.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models as m
from app.storage import ObjectStore
from asli_core.domain import ConsentPurpose

log = logging.getLogger(__name__)
FINALIZE_AFTER_DAYS = 30


@dataclass
class DeletionReport:
    user_id: str
    images_deleted: int = 0
    contributions_detached: int = 0
    rows_deleted: int = 0
    image_errors: int = 0


async def delete_account(
    session: AsyncSession, user_id: str, store: ObjectStore, *, now: datetime | None = None
) -> DeletionReport:
    now = now or datetime.now(UTC)
    user = await session.get(m.User, user_id, with_for_update=True)
    rep = DeletionReport(user_id=user_id)
    if user is None or user.deleted_at is not None:
        return rep

    # 1. Screenshots and raw OCR text.
    vers = (
        await session.scalars(select(m.Verification).where(m.Verification.user_id == user_id))
    ).all()
    for v in vers:
        if v.image_key:
            try:
                await asyncio.to_thread(store.delete, v.image_key)
                v.image_key = None
                v.image_deleted_at = now
                rep.images_deleted += 1
            except Exception:
                # Left for purge_images, which retries daily and always within 7 days.
                log.warning("deletion: could not delete screenshot %s", v.id, exc_info=True)
                rep.image_errors += 1
        v.raw_blocks = None
    exports = (
        await session.scalars(select(m.DataExport).where(m.DataExport.user_id == user_id))
    ).all()
    for e in exports:
        if e.object_key:
            try:
                await asyncio.to_thread(store.delete, e.object_key)
            except Exception:
                log.warning("deletion: could not delete export %s", e.id, exc_info=True)
    await session.flush()

    # 2. Detach contributions from the user id.
    detach: list[tuple[Any, Any]] = [
        (m.PriceObservation, m.PriceObservation.contributor_user_id),
        (m.Verification, m.Verification.user_id),
        (m.Quote, m.Quote.user_id),
        (m.AffiliateClick, m.AffiliateClick.user_id),
        (m.HouseholdInvite, m.HouseholdInvite.used_by),
    ]
    for model, col in detach:
        res = await session.execute(update(model).where(col == user_id).values({col.key: None}))
        rep.contributions_detached += res.rowcount or 0  # type: ignore[attr-defined]

    # 3. Delete personal rows.
    personal: list[tuple[Any, Any]] = [
        (m.PushToken, m.PushToken.user_id),
        (m.Address, m.Address.user_id),
        (m.UserMembership, m.UserMembership.user_id),
        (m.Alert, m.Alert.user_id),
        (m.Cart, m.Cart.user_id),
        (m.HouseholdMember, m.HouseholdMember.user_id),
        (m.HouseholdInvite, m.HouseholdInvite.created_by),
        (m.Household, m.Household.owner_user_id),
        (m.SavingsEntry, m.SavingsEntry.user_id),
        (m.SavingsLedger, m.SavingsLedger.user_id),
        (m.NotificationLog, m.NotificationLog.user_id),
        (m.DataExport, m.DataExport.user_id),
        (m.WaitlistEntry, m.WaitlistEntry.user_id),
    ]
    for model, col in personal:
        res = await session.execute(delete(model).where(col == user_id))
        rep.rows_deleted += res.rowcount or 0  # type: ignore[attr-defined]

    # 4. Withdraw every consent and close the account.
    for purpose in ConsentPurpose:
        session.add(
            m.Consent(user_id=user_id, purpose=purpose, version="deletion", granted=False, ts=now)
        )
    user.deleted_at = now
    user.auth_provider = "deleted"
    user.auth_sub = str(user.id)
    session.add(
        m.AuditLog(
            actor="user",
            action="account.delete",
            entity="users",
            entity_id=user_id,
            diff={
                "images_deleted": rep.images_deleted,
                "contributions_detached": rep.contributions_detached,
                "rows_deleted": rep.rows_deleted,
            },
        )
    )
    await session.flush()
    return rep


@dataclass
class FinalizeReport:
    users_removed: int = 0


async def finalize_deletions(
    session: AsyncSession, *, now: datetime | None = None, batch: int = 500
) -> FinalizeReport:
    """Hard-delete accounts whose deletion was requested FINALIZE_AFTER_DAYS ago."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=FINALIZE_AFTER_DAYS)
    ids = (
        await session.scalars(
            select(m.User.id)
            .where(m.User.deleted_at.is_not(None), m.User.deleted_at < cutoff)
            .limit(batch)
        )
    ).all()
    if ids:
        await session.execute(delete(m.User).where(m.User.id.in_(ids)))
    await session.flush()
    return FinalizeReport(users_removed=len(ids))
