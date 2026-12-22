"""Public, unauthenticated aggregates (city fee index pages)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FeeIndexMonthly
from app.db.session import get_session
from app.routers.b2b import fee_index_rows

router = APIRouter(prefix="/public", tags=["public"])

METHODOLOGY = (
    "Averages of the fees shown on checkout screenshots that AsliTotal users chose to share, "
    "grouped by platform and city for one calendar month (IST). A platform appears only when at "
    "least 5 orders were shared for that city and month. Fees include delivery, handling, "
    "small-cart, surge and late-night charges; they exclude item prices and tips. "
    "Not affiliated with any platform."
)


@router.get("/fee-index/{city}")
async def public_fee_index(
    city: str, session: Annotated[AsyncSession, Depends(get_session)]
) -> dict[str, Any]:
    rows = list(
        await session.scalars(
            select(FeeIndexMonthly)
            .where(func.lower(FeeIndexMonthly.city) == city.lower())
            .order_by(FeeIndexMonthly.month.desc(), FeeIndexMonthly.avg_fees_paise)
            .limit(240)
        )
    )
    months = sorted({r.month for r in rows}, reverse=True)
    return {
        "city": rows[0].city if rows else city,
        "latest_month": months[0] if months else None,
        "months": months,
        "rows": fee_index_rows(rows),
        "methodology": METHODOLOGY,
    }
