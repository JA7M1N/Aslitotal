from datetime import datetime

from sqlalchemy import and_, any_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import FeeRuleSet
from asli_core.domain import FeeRuleStatus, PlatformId


async def active_fee_rule_set(
    session: AsyncSession,
    platform_id: PlatformId,
    pincode: str,
    city: str,
    at: datetime,
) -> FeeRuleSet | None:
    """Active rule set for platform+pincode at time `at`.

    The most specific scope wins: listed pincode > city > "*" (national). Ties go to the
    latest effective_from. A rule set with a non-empty scope_pincodes applies only there.
    """
    specificity = case(
        (literal(pincode) == any_(FeeRuleSet.scope_pincodes), 3),
        (FeeRuleSet.scope_city == city, 2),
        else_=1,
    )
    stmt = (
        select(FeeRuleSet)
        .where(
            FeeRuleSet.platform_id == platform_id,
            FeeRuleSet.status == FeeRuleStatus.ACTIVE,
            FeeRuleSet.effective_from <= at,
            or_(FeeRuleSet.effective_to.is_(None), FeeRuleSet.effective_to > at),
            or_(
                literal(pincode) == any_(FeeRuleSet.scope_pincodes),
                # A set that lists pincodes applies only to those pincodes.
                and_(
                    func.cardinality(FeeRuleSet.scope_pincodes) == 0,
                    FeeRuleSet.scope_city.in_([city, "*"]),
                ),
            ),
        )
        .order_by(specificity.desc(), FeeRuleSet.effective_from.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()
