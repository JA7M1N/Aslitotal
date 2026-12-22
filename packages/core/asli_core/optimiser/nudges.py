"""Nudges: small actions that lower the total (threshold gaps, timing, memberships)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from asli_core.fees import RuleSet, compute_fees
from asli_core.optimiser.types import CompareContext, Option, name, rupees

TIME_NUDGE_MINUTES = 60
MEMBERSHIP_NAMES = {
    "zepto_club": "Zepto Club",
    "swiggy_one": "Swiggy One",
    "amazon_prime": "Amazon Prime",
    "other": "a membership",
}


def threshold_nudges(option: Option) -> list[str]:
    out: list[str] = []
    for platform, fees in option.fees.items():
        by_id = {line.fee_id: line for line in fees.lines}
        for fee_id, gap in sorted(fees.threshold_gap_paise.items()):
            line = by_id.get(fee_id)
            if line is None or line.expected <= 0 or gap >= line.expected:
                continue
            prefix = f"{name(platform)}: " if option.kind == "split" else ""
            out.append(
                f"{prefix}Add {rupees(gap)} to remove the {rupees(line.expected)} "
                f"{line.label.lower()}"
            )
    return out


def time_nudges(option: Option, rule_sets: dict[str, RuleSet], ctx: CompareContext) -> list[str]:
    out: list[str] = []
    now = datetime.combine(date(2000, 1, 1), ctx.local_time)
    for platform in option.platforms:
        rs = rule_sets.get(platform)
        if rs is None:
            continue
        for fee in rs.config.fees:
            if fee.type != "time_window" or fee.window is None:
                continue
            if fee.window.contains(ctx.local_time):
                continue
            h, m = (int(x) for x in fee.window.start.split(":"))
            start = now.replace(hour=h, minute=m)
            if start < now:
                start += timedelta(days=1)
            if start - now <= timedelta(minutes=TIME_NUDGE_MINUTES):
                out.append(f"{name(platform)}: {fee.label} applies after {fee.window.start}")
    return out


def membership_nudges(
    option: Option, rule_sets: dict[str, RuleSet], ctx: CompareContext
) -> list[str]:
    if option.kind != "single":
        return []
    platform = option.platforms[0]
    rs = rule_sets.get(platform)
    current = option.fees.get(platform)
    if rs is None or current is None:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for ov in rs.config.membership_overrides:
        if ov.membership in ctx.memberships or ov.membership in seen:
            continue
        seen.add(ov.membership)
        alt = compute_fees(
            rs,
            option.subtotal_paise,
            ctx.fee_context(platform, memberships=ctx.memberships | {ov.membership}),
        )
        if alt.total_expected < current.total_expected:
            total = option.total_expected - current.total_expected + alt.total_expected
            out.append(
                f"With {MEMBERSHIP_NAMES.get(ov.membership, ov.membership)} this would be "
                f"{rupees(total)}"
            )
    return out


def nudges_for(option: Option, rule_sets: dict[str, RuleSet], ctx: CompareContext) -> list[str]:
    return [
        *threshold_nudges(option),
        *time_nudges(option, rule_sets, ctx),
        *membership_nudges(option, rule_sets, ctx),
    ]
