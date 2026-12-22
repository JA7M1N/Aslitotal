from datetime import time

import pytest

from asli_core.accuracy import (
    CellStats,
    QuotedLine,
    ReputationEvent,
    adjusted_expected,
    bias_alert,
    is_outlier,
    is_verified,
    item_overlap,
    median,
    median_abs_deviation,
    merge_cells,
    quote_error,
    summarise,
    time_band,
    update_reputation,
)


@pytest.mark.parametrize(
    ("t", "band"),
    [
        (time(5, 59), "late"),
        (time(6, 0), "day"),
        (time(18, 59), "day"),
        (time(19, 0), "peak"),
        (time(21, 59), "peak"),
        (time(22, 0), "late"),
        (time(23, 30), "late"),
        (time(0, 0), "late"),  # across midnight stays in the same band
        (time(2, 15), "late"),
    ],
)
def test_time_band_boundaries(t: time, band: str) -> None:
    assert time_band(t) == band


def test_quote_error_same_basket() -> None:
    lines = [QuotedLine("a", 2, 2800), QuotedLine("b", 1, 2800)]
    assert quote_error(14900, 14400, lines, {"a": 2, "b": 1}) == 500
    assert quote_error(14000, 14400, lines, {"a": 2, "b": 1}) == -400


def test_quote_error_scales_for_qty_and_extra_items() -> None:
    lines = [QuotedLine("a", 2, 2800), QuotedLine("b", 1, 2800), QuotedLine("c", 1, 5000)]
    # bought 3 of a, no c, plus an unquoted item worth ₹20
    exp = adjusted_expected(20000, lines, {"a": 3, "b": 1}, extra_actual_paise=2000)
    assert exp == 20000 + 2800 - 5000 + 2000
    assert quote_error(exp + 300, 20000, lines, {"a": 3, "b": 1}, 2000) == 300


def test_item_overlap() -> None:
    assert item_overlap({"a": 1, "b": 1, "c": 1}, {"a": 2, "b": 1, "c": 1}) == 1.0
    assert item_overlap({"a": 1, "b": 1, "c": 1, "d": 1}, {"a": 1, "b": 1, "c": 1}) == 0.75
    assert item_overlap({"a": 1, "b": 1, "c": 1}, {"a": 1, "x": 1, "y": 1}) == pytest.approx(1 / 3)
    assert item_overlap({}, {"a": 1}) == 0.0
    assert item_overlap({"a": 0}, {"a": 1}) == 0.0


def test_summarise_and_badge_thresholds() -> None:
    s = summarise([0, 500, -1000, 1001, -2000])
    assert s == CellStats(n=5, pct_within_1000=0.6, mae_paise=900, bias_paise=-300)
    assert summarise([]) == CellStats(0, 0.0, 0, 0)
    assert not s.verified
    assert is_verified(20, 0.85) and not is_verified(19, 1.0) and not is_verified(20, 0.849)
    good = summarise([100] * 17 + [5000] * 3)  # 85% within ₹10
    assert good.n == 20 and good.pct_within_1000 == 0.85 and good.verified


def test_bias_alert_needs_n_and_size() -> None:
    assert bias_alert(summarise([1600] * 20))
    assert not bias_alert(summarise([1600] * 19))
    assert not bias_alert(summarise([1500] * 30))
    assert bias_alert(summarise([-1600] * 25))


def test_merge_cells_weights_by_n() -> None:
    merged = merge_cells(
        [CellStats(10, 1.0, 100, 100), CellStats(30, 0.5, 500, -100), CellStats(0, 0, 0, 0)]
    )
    assert merged == CellStats(40, 0.625, 400, -50)
    assert merge_cells([]).n == 0


def test_outliers_use_mad_with_floor() -> None:
    others = [5000, 5100, 4900, 5000, 5050]
    assert median(others) == 5000 and median_abs_deviation(others) == 50
    assert is_outlier(5200, others) is False  # within 3 x max(MAD, 2% floor=100) = 300
    assert is_outlier(5400, others) is True
    assert is_outlier(9999, [5000, 5000]) is None  # no consensus yet
    assert is_outlier(5000, [5000, 5000, 5000]) is False
    assert median([1, 2, 3, 4]) == 2.5
    with pytest.raises(ValueError):
        median([])


def test_reputation_moves_and_clamps() -> None:
    assert update_reputation(0.5, ReputationEvent.AGREES) == 0.52
    assert update_reputation(0.5, ReputationEvent.OUTLIER) == 0.4
    assert update_reputation(0.5, ReputationEvent.INCONSISTENT) == 0.45
    assert update_reputation(0.99, ReputationEvent.AGREES) == 1.0
    assert update_reputation(0.05, ReputationEvent.OUTLIER) == 0.0
