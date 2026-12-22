"""Fee rules engine: fee lines with min/expected/max for a cart subtotal and context."""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from asli_core.domain import PlatformId
from asli_core.fees.config import Fee, FeeConfig, RuleSet, ThresholdOverride

CONDITION_PRIOR = float(os.environ.get("CONDITION_PRIOR", "0.3"))

Activity = Literal["active", "possible", "inactive"]


@dataclass(frozen=True)
class FeeContext:
    platform_id: PlatformId
    pincode: str
    city: str
    local_time: time
    conditions: frozenset[str] = frozenset()  # {"rain", "high_demand"} if known
    conditions_unknown: bool = False  # True: condition fees are possible (min 0, max range)
    memberships: frozenset[str] = frozenset()
    user_flags: frozenset[str] = frozenset()  # e.g. {"dmart_first3"}


@dataclass(frozen=True)
class FeeLine:
    fee_id: str
    label: str
    category: str
    min: int
    expected: int
    max: int
    reason: str
    assumed: bool = False


@dataclass
class FeeResult:
    rule_set_version: str
    rule_set_id: str | None
    lines: list[FeeLine]
    meets_min_order: bool
    min_order_paise: int
    threshold_gap_paise: dict[str, int] = field(default_factory=dict)
    pickup_available: bool = False

    @property
    def total_min(self) -> int:
        return sum(line.min for line in self.lines)

    @property
    def total_expected(self) -> int:
        return sum(line.expected for line in self.lines)

    @property
    def total_max(self) -> int:
        return sum(line.max for line in self.lines)


class NoRuleSet(LookupError):
    pass


def round_rupee(paise: float) -> int:
    """Round to whole rupees (100 paise), half up."""
    return int((Decimal(str(paise)) / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)) * 100


def _pct(paise: int, rate_bp: int) -> int:
    return int((Decimal(paise) * rate_bp / 10000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _mid(lo: int, hi: int) -> int:
    return lo if lo == hi else round_rupee((lo + hi) / 2)


# --- rule-set selection -----------------------------------------------------------------------


def _specificity(rs: RuleSet, ctx: FeeContext) -> int | None:
    scope = rs.config.scope
    if scope.pincodes:
        return 3 if ctx.pincode in scope.pincodes else None
    if scope.city == ctx.city:
        return 2
    if scope.city == "*":
        return 1
    return None


def select_rule_set(rule_sets: Sequence[RuleSet], ctx: FeeContext, at: datetime) -> RuleSet:
    """Most specific active scope wins (pincode > city > "*"); ties: latest effective_from."""
    best: tuple[int, datetime, RuleSet] | None = None
    for rs in rule_sets:
        cfg = rs.config
        if rs.status != "active" or cfg.platform != ctx.platform_id.value:
            continue
        if cfg.effective_from > at or (rs.effective_to is not None and rs.effective_to <= at):
            continue
        spec = _specificity(rs, ctx)
        if spec is None:
            continue
        if best is None or (spec, cfg.effective_from) > (best[0], best[1]):
            best = (spec, cfg.effective_from, rs)
    if best is None:
        raise NoRuleSet(f"no active fee rule set for {ctx.platform_id.value} at {ctx.pincode}")
    return best[2]


# --- computation --------------------------------------------------------------------------------


def _override_activity(ov: ThresholdOverride, ctx: FeeContext) -> Activity:
    if ov.when.window is not None and ov.when.window.contains(ctx.local_time):
        return "active"
    if ov.when.conditions_any:
        if set(ov.when.conditions_any) & ctx.conditions:
            return "active"
        if ctx.conditions_unknown:
            return "possible"
    return "inactive"


def _threshold_line(
    fee: Fee, below: tuple[int, int], amount: tuple[int, int], subtotal: int
) -> tuple[int, int, int, str]:
    """(min, expected, max, reason) for a threshold fee with a (possibly ranged) threshold."""
    lo_t, hi_t = below
    lo_a, hi_a = amount
    mid_a = _mid(lo_a, hi_a)
    if subtotal < lo_t:
        return lo_a, mid_a, hi_a, f"subtotal below ₹{lo_t / 100:g}"
    if subtotal >= hi_t:
        return 0, 0, 0, f"waived at or above ₹{hi_t / 100:g}"
    exp = mid_a if subtotal < (lo_t + hi_t) / 2 else 0
    return 0, exp, hi_a, f"threshold between ₹{lo_t / 100:g} and ₹{hi_t / 100:g}"


def _override_range(ov: ThresholdOverride) -> tuple[int, int]:
    if ov.applies_below_paise_range is not None:
        a, b = ov.applies_below_paise_range
        return min(a, b), max(a, b)
    v = ov.applies_below_paise or 0
    return v, v


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], p: float) -> tuple[int, int, int]:
    """Possible switch from a to b with probability p."""
    exp = round_rupee((1 - p) * a[1] + p * b[1]) if a[1] != b[1] else a[1]
    return min(a[0], b[0]), exp, max(a[2], b[2])


def compute_fees(rule_set: RuleSet, subtotal_paise: int, ctx: FeeContext) -> FeeResult:
    cfg: FeeConfig = rule_set.config
    lines: list[FeeLine] = []
    gaps: dict[str, int] = {}

    for fee in cfg.fees:
        amount = fee.amount_range()
        reason = ""
        flag = next(
            (o for o in cfg.user_flag_overrides if o.fee_id == fee.id and o.flag in ctx.user_flags),
            None,
        )
        member = next(
            (
                o
                for o in cfg.membership_overrides
                if o.fee_id == fee.id and o.membership in ctx.memberships
            ),
            None,
        )
        if member is not None and member.amount_paise is not None:
            amount = (member.amount_paise, member.amount_paise)

        if fee.type == "flat":
            lo, exp, hi = amount[0], _mid(*amount), amount[1]
            reason = "charged on every order"
        elif fee.type == "threshold":
            below = fee.threshold_range()
            assert below is not None
            overrides = [o for o in cfg.threshold_overrides if o.fee_id == fee.id]
            if member is not None and member.applies_below_paise is not None:
                below = (member.applies_below_paise, member.applies_below_paise)
                lo, exp, hi, reason = _threshold_line(fee, below, amount, subtotal_paise)
                reason += f" ({member.membership})"
            else:
                lo, exp, hi, reason = _threshold_line(fee, below, amount, subtotal_paise)
                for ov in overrides:
                    act = _override_activity(ov, ctx)
                    if act == "inactive":
                        continue
                    ov_below = _override_range(ov)
                    o = _threshold_line(fee, ov_below, amount, subtotal_paise)
                    if act == "active":
                        lo, exp, hi, reason = o[0], o[1], o[2], o[3] + " (peak override)"
                        below = ov_below
                    else:
                        lo, exp, hi = _blend((lo, exp, hi), o[:3], CONDITION_PRIOR)
                        reason += "; may rise if demand/rain override applies"
            if hi > 0 and flag is None and subtotal_paise < below[1]:
                gaps[fee.id] = below[1] - subtotal_paise
        elif fee.type == "time_window":
            assert fee.window is not None
            if fee.window.contains(ctx.local_time):
                lo, exp, hi = amount[0], _mid(*amount), amount[1]
                reason = f"{fee.window.start}-{fee.window.end} IST"
            else:
                continue
        elif fee.type == "condition":
            if fee.condition in ctx.conditions:
                lo, exp, hi = amount[0], _mid(*amount), amount[1]
                reason = f"{fee.condition} reported"
            elif ctx.conditions_unknown:
                lo, exp, hi = 0, round_rupee(CONDITION_PRIOR * _mid(*amount)), amount[1]
                reason = f"possible if {fee.condition}"
            else:
                continue
        else:  # percentage
            assert fee.rate_bp is not None
            v = _pct(subtotal_paise, fee.rate_bp)
            if fee.cap_paise is not None:
                v = min(v, fee.cap_paise)
            lo = exp = hi = v
            reason = f"{fee.rate_bp / 100:g}% of subtotal"

        if flag is not None:
            lo = exp = hi = flag.amount_paise
            reason = f"{flag.flag} applies"
        if member is not None and member.amount_paise is not None and fee.type == "flat":
            reason = f"{member.membership} rate"
        lines.append(FeeLine(fee.id, fee.label, fee.category, lo, exp, hi, reason, fee.assumed))

    if cfg.gst is not None:
        taxed = [line for line in lines if line.fee_id in cfg.gst.applies_to]
        if taxed:
            rate = cfg.gst.rate_bp
            g = (
                sum(_pct(line.min, rate) for line in taxed),
                sum(_pct(line.expected, rate) for line in taxed),
                sum(_pct(line.max, rate) for line in taxed),
            )
            if g[2] > 0:
                lines.append(
                    FeeLine(
                        "gst",
                        f"GST on fees ({rate / 100:g}%)",
                        "other",
                        g[0],
                        g[1],
                        g[2],
                        "GST on " + ", ".join(line.fee_id for line in taxed),
                        any(line.assumed for line in taxed),
                    )
                )

    return FeeResult(
        rule_set_version=cfg.version,
        rule_set_id=rule_set.id,
        lines=lines,
        meets_min_order=subtotal_paise >= cfg.min_order_paise,
        min_order_paise=cfg.min_order_paise,
        threshold_gap_paise=gaps,
        pickup_available=bool(cfg.pickup_option and cfg.pickup_option.available),
    )
