"""Typed view of a fee rule set config (see packages/fee-rules/fee_rules.schema.json)."""

from __future__ import annotations

from datetime import datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FeeKind = Literal["flat", "threshold", "time_window", "condition", "percentage"]
Category = Literal[
    "delivery",
    "handling",
    "small_cart",
    "rain",
    "late_night",
    "surge",
    "platform",
    "packaging",
    "other",
]
Condition = Literal["rain", "high_demand"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class Window(_Model):
    start: str
    end: str

    def contains(self, t: time) -> bool:
        """End-exclusive; a window whose end is before its start crosses midnight."""
        s, e = _hhmm(self.start), _hhmm(self.end)
        if s <= e:
            return s <= t < e
        return t >= s or t < e


def _hhmm(v: str) -> time:
    h, m = v.split(":")
    return time(int(h), int(m))


class Fee(_Model):
    id: str
    type: FeeKind
    label: str
    category: Category
    assumed: bool = False
    amount_paise: int | None = None
    range_paise: tuple[int, int] | None = None
    applies_below_paise: int | None = None
    applies_below_paise_range: tuple[int, int] | None = None
    window: Window | None = None
    condition: Condition | None = None
    rate_bp: int | None = None
    cap_paise: int | None = None

    def amount_range(self) -> tuple[int, int]:
        if self.range_paise is not None:
            lo, hi = self.range_paise
            return min(lo, hi), max(lo, hi)
        return (self.amount_paise or 0, self.amount_paise or 0)

    def threshold_range(self) -> tuple[int, int] | None:
        if self.applies_below_paise_range is not None:
            lo, hi = self.applies_below_paise_range
            return min(lo, hi), max(lo, hi)
        if self.applies_below_paise is not None:
            return self.applies_below_paise, self.applies_below_paise
        return None


class When(_Model):
    window: Window | None = None
    conditions_any: tuple[Condition, ...] = ()


class ThresholdOverride(_Model):
    fee_id: str
    when: When
    applies_below_paise: int | None = None
    applies_below_paise_range: tuple[int, int] | None = None


class MembershipOverride(_Model):
    membership: str
    fee_id: str
    applies_below_paise: int | None = None
    amount_paise: int | None = None


class UserFlagOverride(_Model):
    flag: str
    fee_id: str
    amount_paise: int


class Gst(_Model):
    applies_to: tuple[str, ...]
    rate_bp: int


class Pickup(_Model):
    available: bool
    fee_paise: int = 0


class Scope(_Model):
    city: str = "*"
    pincodes: tuple[str, ...] = ()


class FeeConfig(_Model):
    platform: str
    version: str
    effective_from: datetime
    source: str
    scope: Scope
    min_order_paise: int = 0
    fees: tuple[Fee, ...] = ()
    threshold_overrides: tuple[ThresholdOverride, ...] = ()
    membership_overrides: tuple[MembershipOverride, ...] = ()
    user_flag_overrides: tuple[UserFlagOverride, ...] = ()
    gst: Gst | None = None
    pickup_option: Pickup | None = None
    notes: str | None = None


class RuleSet(_Model):
    """A stored rule set: config plus lifecycle metadata."""

    id: str | None = None
    status: Literal["draft", "active", "retired"] = "active"
    effective_to: datetime | None = None
    config: FeeConfig = Field(...)

    @property
    def platform(self) -> str:
        return self.config.platform

    @property
    def version(self) -> str:
        return self.config.version
