"""Price alerts: when to push, and what to say."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

ALERT_COOLDOWN = timedelta(hours=24)


def unit_price(price_paise: int, net_qty: float, unit: str, pack_count: int = 1) -> int:
    """Paise per 100 g / 100 ml, or per piece."""
    total = net_qty * max(pack_count, 1)
    if total <= 0:
        return price_paise
    per = 1 if unit == "pcs" else 100
    return round(price_paise * per / total)


def thirty_day_low(prices: Iterable[tuple[datetime, int]], now: datetime) -> int | None:
    since = now - timedelta(days=30)
    window = [p for at, p in prices if since <= at <= now]
    return min(window) if window else None


@dataclass(frozen=True)
class AlertCheck:
    condition_met: bool
    notify: bool


def check_alert(
    *,
    price_paise: int | None,
    unit_price_paise: int | None,
    target_price_paise: int | None,
    target_unit_price_paise: int | None,
    was_met: bool,
    last_notified_at: datetime | None,
    now: datetime,
) -> AlertCheck:
    """Push once when the condition becomes true; never more than once per 24 h.

    The condition re-arms only after it has been false (price went back up), so a price
    that stays low does not push every day.
    """
    met = False
    if price_paise is not None and target_price_paise is not None:
        met = price_paise <= target_price_paise
    if unit_price_paise is not None and target_unit_price_paise is not None:
        met = met or unit_price_paise <= target_unit_price_paise
    cooled = last_notified_at is None or now - last_notified_at >= ALERT_COOLDOWN
    return AlertCheck(condition_met=met, notify=met and not was_met and cooled)


def _rupees(paise: int) -> str:
    return f"₹{paise // 100}" if paise % 100 == 0 else f"₹{paise / 100:.2f}"


def alert_message(
    title: str,
    platform_name: str,
    price_paise: int,
    target_paise: int,
    mrp_paise: int | None,
    low_30d_paise: int | None,
    *,
    unit_basis: str | None = None,
) -> str:
    target = f"{_rupees(target_paise)} {unit_basis}" if unit_basis else _rupees(target_paise)
    msg = f"{title} is {_rupees(price_paise)} on {platform_name} (your target {target})."
    # A shown discount gets context: the lowest price we saw in 30 days.
    if mrp_paise is not None and mrp_paise > price_paise and low_30d_paise is not None:
        msg += f" 30-day low: {_rupees(low_30d_paise)}."
    return msg
