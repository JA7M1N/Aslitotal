"""Plan limits for B2B orgs. Enforced in the API; shown in the dashboard."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class PlanLimits:
    watchlists: int
    products_per_watchlist: int
    pincodes_per_watchlist: int
    history_days: int
    exports_per_day: int
    requests_per_day: int


PLANS: dict[str, PlanLimits] = {
    "pilot": PlanLimits(2, 25, 10, 30, 2, 2_000),
    "growth": PlanLimits(10, 200, 50, 180, 10, 20_000),
    "enterprise": PlanLimits(100, 2_000, 500, 730, 100, 500_000),
}


def limits_for(plan: str) -> PlanLimits:
    return PLANS.get(plan, PLANS["pilot"])


def limits_dict(plan: str) -> dict[str, int]:
    return asdict(limits_for(plan))
