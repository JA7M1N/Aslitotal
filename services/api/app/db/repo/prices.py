from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PriceObservation


async def latest_price(
    session: AsyncSession, listing_id: str, pincode: str
) -> PriceObservation | None:
    """Newest observation for one listing at one pincode (uses the DESC composite index)."""
    stmt = (
        select(PriceObservation)
        .where(PriceObservation.listing_id == listing_id, PriceObservation.pincode == pincode)
        .order_by(PriceObservation.observed_at.desc(), PriceObservation.id.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def latest_prices(
    session: AsyncSession, listing_ids: Sequence[str], pincode: str
) -> dict[str, PriceObservation]:
    """Newest observation per listing at a pincode, for many listings in one query."""
    if not listing_ids:
        return {}
    stmt = (
        select(PriceObservation)
        .where(PriceObservation.listing_id.in_(listing_ids), PriceObservation.pincode == pincode)
        .order_by(
            PriceObservation.listing_id,
            PriceObservation.observed_at.desc(),
            PriceObservation.id.desc(),
        )
        .ext(distinct_on(PriceObservation.listing_id))
    )
    return {o.listing_id: o for o in (await session.execute(stmt)).scalars()}
