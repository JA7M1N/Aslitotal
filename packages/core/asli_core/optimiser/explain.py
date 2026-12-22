"""Human-readable explanation lines for every fee and decision."""

from __future__ import annotations

from asli_core.optimiser.types import Option, name, rupees

REASONS = {
    "below_min_order": "below the minimum order",
    "no_fee_rules": "no fee rules for this area yet",
    "not_available": "none of these items are available",
}


def _range(lo: int, exp: int, hi: int) -> str:
    return rupees(exp) if lo == hi else f"{rupees(lo)}–{rupees(hi)} (expected {rupees(exp)})"


def explain_option(option: Option, titles: dict[str, str]) -> list[str]:
    out: list[str] = []
    label = " + ".join(name(p) for p in option.platforms)
    if option.excluded_reason:
        reason = REASONS.get(option.excluded_reason, option.excluded_reason)
        if option.excluded_reason == "below_min_order":
            f = option.fees[option.platforms[0]]
            reason += f" of {rupees(f.min_order_paise)} (cart {rupees(option.subtotal_paise)})"
        out.append(f"{label} not ranked: {reason}.")
    for platform in option.platforms:
        side = option.assignment.get(platform, [])
        pc = option.pricing.get(platform)
        sub = sum(
            line.line_total_paise for line in (pc.lines if pc else []) if line.product_id in side
        )
        prefix = f"{name(platform)}: " if option.kind == "split" else ""
        out.append(f"{prefix}{len(side)} item(s) for {rupees(sub)}.")
        fees = option.fees.get(platform)
        if fees is None:
            continue
        for line in fees.lines:
            if line.max == 0:
                continue
            assumed = ", estimated" if line.assumed else ""
            out.append(
                f"{prefix}{line.label} {_range(line.min, line.expected, line.max)}: "
                f"{line.reason}{assumed}."
            )
        out.append(f"{prefix}Fee rules version {fees.rule_set_version}.")
    for pid in option.substituted:
        out.append(f"{titles.get(pid, pid)}: priced with a similar item (not identical).")
    if option.missing:
        missing = ", ".join(titles.get(p, p) for p in option.missing)
        extra = (
            f" Added {rupees(option.penalty_paise)} (cheapest price elsewhere)"
            " so totals compare fairly."
            if option.penalty_paise
            else ""
        )
        out.append(f"Not available: {missing}.{extra}")
    out.append(
        f"Total {_range(option.total_min, option.total_expected, option.total_max)}, "
        f"confidence {option.confidence:.0%}."
    )
    return out


def explain_split_decision(
    split: Option | None, note: str | None, best_single: Option | None
) -> list[str]:
    if split is not None and best_single is not None:
        saving = best_single.total_expected - split.total_expected
        return [
            f"Splitting between {' and '.join(name(p) for p in split.platforms)} saves "
            f"{rupees(saving)} vs {name(best_single.platforms[0])} alone."
        ]
    if note and note.startswith("split_saving_too_small"):
        _, saving_s, needed_s = note.split(":")
        if int(saving_s) <= 0:
            return ["A 2-app split would not be cheaper than one app."]
        return [
            f"A 2-app split would save only {rupees(max(0, int(saving_s)))} "
            f"(needs at least {rupees(int(needed_s))}), so it is not shown."
        ]
    if note == "split_low_confidence":
        return ["A 2-app split was not shown because some of its prices are uncertain."]
    return []
