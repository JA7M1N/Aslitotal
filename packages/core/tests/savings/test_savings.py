from datetime import UTC, datetime, timedelta

from asli_core.savings import (
    SavingsEntry,
    alert_message,
    check_alert,
    month_key,
    most_used_platform,
    roll_up,
    savings_entry,
    thirty_day_low,
    unit_price,
)

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=UTC)


def test_savings_entry_counts_unwaived_fees_and_floors_savings() -> None:
    fees = [("delivery", 3000, False), ("late_night", 3500, False), ("handling", 900, True)]
    e = savings_entry(fees, 3500, 24100, 26000)
    assert e == SavingsEntry(6500, 3500, 1900, {"delivery": 3000, "late_night": 3500})
    assert savings_entry(fees, 3500, 24100, 23000).savings_paise == 0  # never negative
    assert savings_entry(fees, 3500, 24100, None).savings_paise == 0  # no baseline, no claim
    assert savings_entry([], 500, 1000, None).avoidable_fees_paise == 0  # capped at fees paid


def test_month_key_uses_ist() -> None:
    assert month_key(datetime(2026, 11, 30, 19, 0, tzinfo=UTC)) == "2026-12"  # 00:30 IST on 1 Dec
    assert month_key(datetime(2026, 11, 30, 18, 0, tzinfo=UTC)) == "2026-11"


def test_most_used_platform_breaks_ties_by_recency() -> None:
    assert most_used_platform(["zepto", "blinkit", "zepto"]) == "zepto"
    assert most_used_platform(["zepto", "blinkit"]) == "blinkit"
    assert most_used_platform([]) is None


def test_household_roll_up_by_month() -> None:
    a = SavingsEntry(6500, 3500, 1900, {"delivery": 3000, "late_night": 3500})
    b = SavingsEntry(1500, 0, 0, {"handling": 500, "delivery": 1000})
    months = roll_up([("2026-12", a), ("2026-11", b), ("2026-12", b)])
    assert [m.month for m in months] == ["2026-12", "2026-11"]
    dec = months[0]
    assert (dec.fees_paid_paise, dec.avoidable_fees_paise, dec.savings_paise, dec.checkouts) == (
        8000,
        3500,
        1900,
        2,
    )
    assert dec.top_fee_types(2) == [("delivery", 4000), ("late_night", 3500)]


def test_thirty_day_low() -> None:
    prices = [
        (NOW - timedelta(days=31), 100),  # too old
        (NOW - timedelta(days=29), 250),
        (NOW - timedelta(days=2), 240),
        (NOW + timedelta(days=1), 10),  # future (clock skew): ignored
    ]
    assert thirty_day_low(prices, NOW) == 240
    assert thirty_day_low([], NOW) is None


def test_unit_price() -> None:
    assert unit_price(5600, 500, "ml") == 1120
    assert unit_price(2800, 1000, "g") == 280
    assert unit_price(1200, 6, "pcs") == 200
    assert unit_price(1200, 3, "pcs", pack_count=2) == 200
    assert unit_price(1200, 0, "g") == 1200


def test_alert_throttle_fires_once_per_condition() -> None:
    kw = {"unit_price_paise": None, "target_unit_price_paise": None, "now": NOW}
    first = check_alert(
        price_paise=240, target_price_paise=250, was_met=False, last_notified_at=None, **kw
    )
    assert first.condition_met and first.notify
    # Still low an hour later: no second push.
    again = check_alert(
        price_paise=239, target_price_paise=250, was_met=True, last_notified_at=NOW, **kw
    )
    assert again.condition_met and not again.notify
    # Price went up (re-arms), then down again within 24 h: throttled.
    up = check_alert(
        price_paise=260, target_price_paise=250, was_met=True, last_notified_at=NOW, **kw
    )
    assert not up.condition_met and not up.notify
    kw2 = {**kw, "now": NOW + timedelta(hours=5)}
    throttled = check_alert(
        price_paise=240, target_price_paise=250, was_met=False, last_notified_at=NOW, **kw2
    )
    assert throttled.condition_met and not throttled.notify
    kw3 = {**kw, "now": NOW + timedelta(hours=24)}
    later = check_alert(
        price_paise=240, target_price_paise=250, was_met=False, last_notified_at=NOW, **kw3
    )
    assert later.notify


def test_alert_on_unit_price() -> None:
    r = check_alert(
        price_paise=5600,
        unit_price_paise=1120,
        target_price_paise=None,
        target_unit_price_paise=1200,
        was_met=False,
        last_notified_at=None,
        now=NOW,
    )
    assert r.notify


def test_alert_message_adds_30_day_low_only_for_discounts() -> None:
    assert alert_message("Amul Butter 500 g", "Zepto", 24500, 25000, 27500, 23900) == (
        "Amul Butter 500 g is ₹245 on Zepto (your target ₹250). 30-day low: ₹239."
    )
    assert alert_message("Amul Butter 500 g", "Zepto", 24500, 25000, 24500, 23900) == (
        "Amul Butter 500 g is ₹245 on Zepto (your target ₹250)."
    )
    assert alert_message("Milk", "Blinkit", 2850, 600, None, None, unit_basis="per 100 ml") == (
        "Milk is ₹28.50 on Blinkit (your target ₹6 per 100 ml)."
    )
