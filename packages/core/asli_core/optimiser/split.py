"""Best 2-app split: greedy assignment + local search, with fee-threshold repair."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import combinations

from asli_core.fees import FeeResult, compute_fees
from asli_core.optimiser.single import missing_penalty
from asli_core.optimiser.types import (
    CartLine,
    CompareContext,
    Option,
    PlatformCartPrice,
    PricedLine,
    RuleSets,
)

SPLIT_MIN_SAVING_PAISE = 3000
SPLIT_MIN_SAVING_SHARE = 0.05
SPLIT_MIN_SIDE_CONFIDENCE = 0.6
MAX_PASSES = 20


class _Fees:
    """Memoised compute_fees by (platform, subtotal)."""

    def __init__(self, rule_sets: RuleSets, ctx: CompareContext) -> None:
        self.rule_sets = rule_sets
        self.ctx = ctx
        self.cache: dict[tuple[str, int], FeeResult] = {}

    def __call__(self, platform: str, subtotal: int) -> FeeResult:
        key = (platform, subtotal)
        hit = self.cache.get(key)
        if hit is None:
            hit = compute_fees(self.rule_sets[platform], subtotal, self.ctx.fee_context(platform))
            self.cache[key] = hit
        return hit


def _side_cost(fees: _Fees, platform: str, subtotal: int) -> int | None:
    """Expected subtotal + fees, or None if the side fails the minimum order."""
    if subtotal == 0:
        return 0
    f = fees(platform, subtotal)
    if not f.meets_min_order:
        return None
    return subtotal + f.total_expected


def _cost(fees: _Fees, a: str, b: str, sa: int, sb: int) -> int | None:
    ca, cb = _side_cost(fees, a, sa), _side_cost(fees, b, sb)
    if ca is None or cb is None:
        return None
    return ca + cb


def _side_confidence(lines: list[PricedLine]) -> float:
    w = sum(x.line_total_paise for x in lines)
    return sum(x.confidence * x.line_total_paise for x in lines) / w if w else 0.0


def split_pair(
    a: str,
    b: str,
    pricing: dict[str, PlatformCartPrice],
    fees: _Fees,
) -> tuple[int, dict[str, str]] | None:
    """Optimise the assignment for one pair. Returns (expected total, product -> platform)."""
    la = {x.product_id: x for x in pricing[a].lines}
    lb = {x.product_id: x for x in pricing[b].lines}
    items = sorted(set(la) | set(lb))
    if not items:
        return None
    assign: dict[str, str] = {}
    for pid in items:
        if pid in la and pid in lb:
            pa, pb = la[pid].line_total_paise, lb[pid].line_total_paise
            assign[pid] = a if (pa, a) <= (pb, b) else b
        else:
            assign[pid] = a if pid in la else b

    def subtotals() -> tuple[int, int]:
        sa = sum(la[p].line_total_paise for p, s in assign.items() if s == a)
        sb = sum(lb[p].line_total_paise for p, s in assign.items() if s == b)
        return sa, sb

    sa, sb = subtotals()
    best = _cost(fees, a, b, sa, sb)
    movable = [p for p in items if p in la and p in lb]
    for _ in range(MAX_PASSES):
        improved = False
        for pid in movable:
            if assign[pid] == a:
                na, nb = sa - la[pid].line_total_paise, sb + lb[pid].line_total_paise
            else:
                na, nb = sa + la[pid].line_total_paise, sb - lb[pid].line_total_paise
            if na == 0 or nb == 0:
                continue  # never empty a side; that is the single-app option
            c = _cost(fees, a, b, na, nb)
            if c is not None and (best is None or c < best):
                assign[pid] = b if assign[pid] == a else a
                sa, sb, best = na, nb, c
                improved = True
        if not improved:
            break
    if best is None or sa == 0 or sb == 0:
        return None  # infeasible, or reduces to a single app
    return best, assign


def best_split(
    cart: Sequence[CartLine],
    pricing: dict[str, PlatformCartPrice],
    rule_sets: RuleSets,
    ctx: CompareContext,
    best_single_total: int | None,
    cheapest: dict[str, int],
    max_apps: int = 2,
) -> tuple[Option | None, str | None]:
    """Best split worth showing, or (None, reason it was not shown)."""
    if max_apps < 2:
        return None, None
    fees = _Fees(rule_sets, ctx)
    candidates = sorted(p for p in pricing if p in rule_sets and pricing[p].lines)
    best: tuple[int, str, str, dict[str, str]] | None = None
    for a, b in combinations(candidates, 2):
        res = split_pair(a, b, pricing, fees)
        if res is None:
            continue
        total, assign = res
        if best is None or (total, a, b) < (best[0], best[1], best[2]):
            best = (total, a, b, assign)
    if best is None:
        return None, None

    total, a, b, assign = best
    qty = {c.product_id: c.qty for c in cart}
    covered = set(assign)
    missing = [c.product_id for c in cart if c.product_id not in covered]
    penalty = missing_penalty(missing, qty, cheapest)
    lines = {p: {x.product_id: x for x in pricing[p].lines} for p in (a, b)}
    side_lines = {p: [lines[p][pid] for pid, s in sorted(assign.items()) if s == p] for p in (a, b)}
    side_sub = {p: sum(x.line_total_paise for x in side_lines[p]) for p in (a, b)}
    side_fees = {p: fees(p, side_sub[p]) for p in (a, b)}
    side_conf = {p: _side_confidence(side_lines[p]) for p in (a, b)}
    expected = total + penalty
    opt = Option(
        kind="split",
        platforms=[a, b],
        subtotal_paise=side_sub[a] + side_sub[b],
        fees=side_fees,
        penalty_paise=penalty,
        total_min=side_sub[a]
        + side_sub[b]
        + penalty
        + sum(f.total_min for f in side_fees.values()),
        total_expected=expected,
        total_max=side_sub[a]
        + side_sub[b]
        + penalty
        + sum(f.total_max for f in side_fees.values()),
        confidence=round(min(side_conf.values()) * (len(covered) / len(cart)), 4),
        missing=missing,
        substituted=[
            x.product_id for p in (a, b) for x in side_lines[p] if x.substitute_product_id
        ],
        assignment={p: [x.product_id for x in side_lines[p]] for p in (a, b)},
        pricing={p: pricing[p] for p in (a, b)},
        rule_versions=[f"{p}@{side_fees[p].rule_set_version}" for p in (a, b)],
        last_observed_at=max((x.observed_at for p in (a, b) for x in side_lines[p]), default=None),
    )
    if min(side_conf.values()) < SPLIT_MIN_SIDE_CONFIDENCE:
        return None, "split_low_confidence"
    if best_single_total is not None:
        saving = best_single_total - expected
        needed = max(SPLIT_MIN_SAVING_PAISE, round(SPLIT_MIN_SAVING_SHARE * best_single_total))
        if saving < needed:
            return None, f"split_saving_too_small:{saving}:{needed}"
    return opt, None
