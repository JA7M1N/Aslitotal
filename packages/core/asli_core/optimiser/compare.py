"""compare(): ranked single-app options plus the best split worth showing."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from asli_core.optimiser.explain import explain_option, explain_split_decision
from asli_core.optimiser.nudges import nudges_for
from asli_core.optimiser.single import best_single, cheapest_elsewhere, rank_key
from asli_core.optimiser.split import best_split
from asli_core.optimiser.types import (
    CartLine,
    CompareContext,
    Option,
    PriceLookup,
    RuleSets,
    SubstitutesLookup,
    name,
    rupees,
)


@dataclass
class CompareResult:
    options: list[Option]  # ranked eligible options, then excluded ones (rank None)
    explanation: list[str] = field(default_factory=list)
    rule_versions: list[str] = field(default_factory=list)

    @property
    def best(self) -> Option | None:
        return self.options[0] if self.options and self.options[0].rank == 1 else None


def compare(
    cart: Sequence[CartLine],
    platforms: Sequence[str],
    rule_sets: RuleSets,
    ctx: CompareContext,
    price_lookup: PriceLookup,
    substitutes_lookup: SubstitutesLookup | None = None,
    *,
    include_split: bool = True,
    max_age_minutes: int = 180,
) -> CompareResult:
    singles = best_single(
        cart, platforms, rule_sets, ctx, price_lookup, substitutes_lookup, max_age_minutes
    )
    eligible = [o for o in singles if not o.excluded_reason]
    top_single = eligible[0] if eligible else None
    split, note = (None, None)
    if include_split:
        pricing = {o.platforms[0]: o.pricing[o.platforms[0]] for o in singles}
        split, note = best_split(
            cart,
            pricing,
            rule_sets,
            ctx,
            top_single.total_expected if top_single else None,
            cheapest_elsewhere(pricing.values()),
        )
    ranked = sorted([*eligible, *([split] if split else [])], key=rank_key)
    excluded = [o for o in singles if o.excluded_reason]
    titles = {c.product_id: c.title or c.product_id for c in cart}
    for i, o in enumerate(ranked, start=1):
        o.rank = i
    for o in [*ranked, *excluded]:
        o.nudges = nudges_for(o, rule_sets, ctx) if not o.excluded_reason else []
        o.explanation = explain_option(o, titles)
    explanation = explain_split_decision(split, note, top_single)
    if ranked:
        top = ranked[0]
        label = " + ".join(name(p) for p in top.platforms)
        explanation.insert(
            0, f"Cheapest: {label} at {rupees(top.total_expected)} expected (all fees included)."
        )
    versions = sorted({v for o in [*ranked, *excluded] for v in o.rule_versions})
    return CompareResult(
        options=[*ranked, *excluded], explanation=explanation, rule_versions=versions
    )
