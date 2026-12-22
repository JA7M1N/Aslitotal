"""Contributor reputation: scales the confidence of a user's contributed prices."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Contributor, PlatformListing, PriceObservation
from asli_core.accuracy import ReputationEvent, is_outlier, update_reputation
from asli_core.accuracy.reputation import DEFAULT_REPUTATION
from asli_core.domain import PlatformId

CONSENSUS_DAYS = 14


async def get_reputation(session: AsyncSession, user_id: str | None) -> float:
    if user_id is None:
        return DEFAULT_REPUTATION
    score = await session.scalar(select(Contributor.score).where(Contributor.user_id == user_id))
    return DEFAULT_REPUTATION if score is None else float(score)


async def apply_events(
    session: AsyncSession, user_id: str, events: Iterable[ReputationEvent]
) -> float:
    """Apply events in order and persist (row created on first contribution)."""
    await session.execute(insert(Contributor).values(user_id=user_id).on_conflict_do_nothing())
    c = await session.get(Contributor, user_id, with_for_update=True)
    assert c is not None
    c.contributions += 1
    for e in events:
        c.score = update_reputation(c.score, e)
        if e is ReputationEvent.AGREES:
            c.agreements += 1
        elif e is ReputationEvent.OUTLIER:
            c.outliers += 1
    c.updated_at = datetime.now(UTC)
    await session.flush()
    return c.score


async def consensus_prices(
    session: AsyncSession,
    platform_id: PlatformId,
    pincode: str,
    listing_id: str,
    exclude_user: str | None,
    now: datetime | None = None,
) -> list[int]:
    """Recent prices others saw for the same item on the same platform and pincode.

    "Same item" = the same listing, or any listing on that platform matched to the same
    product. The contributor's own observations never count towards their consensus.
    """
    since = (now or datetime.now(UTC)) - timedelta(days=CONSENSUS_DAYS)
    product_id = await session.scalar(
        select(PlatformListing.product_id).where(PlatformListing.id == listing_id)
    )
    listing_ids = select(PlatformListing.id).where(PlatformListing.platform_id == platform_id)
    listing_ids = (
        listing_ids.where(PlatformListing.product_id == product_id)
        if product_id
        else listing_ids.where(PlatformListing.id == listing_id)
    )
    q = select(PriceObservation.price_paise).where(
        PriceObservation.listing_id.in_(listing_ids),
        PriceObservation.pincode == pincode,
        PriceObservation.observed_at >= since,
    )
    if exclude_user:
        q = q.where(
            (PriceObservation.contributor_user_id.is_(None))
            | (PriceObservation.contributor_user_id != exclude_user)
        )
    return [int(p) for p in (await session.scalars(q.limit(200)))]


def price_event(value: int, others: list[int]) -> ReputationEvent | None:
    verdict = is_outlier(value, others)
    if verdict is None:
        return None
    return ReputationEvent.OUTLIER if verdict else ReputationEvent.AGREES
