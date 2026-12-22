"""Optimiser tests on hand-computed carts with the seed fee configs."""

import json
import time as clock
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest

from asli_core.domain import PlatformId
from asli_core.fees import load_rule_sets, select_rule_set
from asli_core.optimiser import (
    CartLine,
    CompareContext,
    PriceQuote,
    SubstituteQuote,
    best_single,
    compare,
    freshness,
    price_cart_on_platform,
)
from asli_core.optimiser.demo import main as demo_main
from asli_core.optimiser.demo import run as demo_run
from asli_core.optimiser.explain import explain_split_decision

NOW = datetime(2026, 12, 1, 6, 30, tzinfo=UTC)  # 12:00 IST
ALL = load_rule_sets()


def ctx(t: str = "12:00", **kw: object) -> CompareContext:
    h, m = (int(x) for x in t.split(":"))
    base: dict[str, object] = {
        "pincode": "560034",
        "city": "Bengaluru",
        "local_time": time(h, m),
        "at": NOW,
        "conditions_unknown": False,
    }
    base.update(kw)
    return CompareContext(**base)  # type: ignore[arg-type]


def rules(c: CompareContext) -> dict[str, object]:
    return {p.value: select_rule_set(ALL, c.fee_context(p.value), NOW) for p in PlatformId}


def lookup(prices: dict[str, dict[str, int]], age_min: int = 0, conf: float = 1.0):  # type: ignore[no-untyped-def]
    def f(pid: str, platform: str) -> PriceQuote | None:
        p = prices.get(pid, {}).get(platform)
        return None if p is None else PriceQuote(p, NOW - timedelta(minutes=age_min), conf)

    return f


def run(
    prices: dict[str, dict[str, int]],
    platforms: list[str],
    c: CompareContext | None = None,
    **kw: object,
):  # type: ignore[no-untyped-def]
    c = c or ctx()
    cart = [CartLine(pid, 1, pid) for pid in prices]
    return compare(cart, platforms, rules(c), c, lookup(prices), **kw)  # type: ignore[arg-type]


def test_zepto_wins_single_app() -> None:
    # One ₹250 item everywhere. Blinkit +₹9 handling; Instamart +₹12 handling +18% GST;
    # Zepto: free delivery at ≥ ₹199 and no handling fee.
    res = run(
        {"x": {"blinkit": 25000, "zepto": 25000, "instamart": 25000}},
        ["blinkit", "zepto", "instamart"],
    )
    totals = [(o.platforms[0], o.total_expected) for o in res.options]
    assert totals == [("zepto", 25000), ("blinkit", 25900), ("instamart", 26416)]
    best = res.best
    assert best is not None and best.rank == 1 and best.rule_versions == ["zepto@2026-11-15.1"]
    assert best.explanation and res.explanation[0].startswith("Cheapest: Zepto at ₹250")
    assert res.rule_versions == [
        "blinkit@2026-11-15.1",
        "instamart@2026-11-15.1",
        "zepto@2026-11-15.1",
    ]


SPLIT_PRICES = {
    "x": {"zepto": 15000, "jiomart": 22000},
    "y": {"zepto": 22000, "jiomart": 15000},
    "z": {"zepto": 4000, "jiomart": 4100},
    "w": {"zepto": 4100, "jiomart": 4000},
}


def test_split_wins_only_after_threshold_repair() -> None:
    # Singles: 45100 on both (no fees above ₹199).
    # Greedy split: Zepto x+z = 19000 (+₹30 delivery), JioMart y+w = 19000 (+₹33) = 44300:
    # saves only ₹8. Moving w to Zepto lifts it over ₹199: 23100 + 15000 + ₹33 = 41400.
    res = run(SPLIT_PRICES, ["zepto", "jiomart"])
    split = res.options[0]
    assert split.kind == "split" and split.rank == 1
    assert split.total_expected == 41400
    assert split.assignment == {"jiomart": ["y"], "zepto": ["w", "x", "z"]}
    assert res.explanation[1] == "Splitting between JioMart and Zepto saves ₹37 vs JioMart alone."
    assert sorted(split.rule_versions) == ["jiomart@2026-11-15.1", "zepto@2026-11-15.1"]
    # JioMart side needs ₹49 more to save a ₹33 fee: not worth a nudge.
    assert not any("Add" in n for n in split.nudges)


def test_split_below_saving_threshold_not_shown() -> None:
    prices = {
        "x": {"zepto": 20000, "jiomart": 20500},
        "y": {"zepto": 20500, "jiomart": 20000},
    }
    res = run(prices, ["zepto", "jiomart"])
    assert all(o.kind == "single" for o in res.options)
    assert "would save only ₹5" in res.explanation[1]
    assert explain_split_decision(None, "split_saving_too_small:-200:3000", None) == [
        "A 2-app split would not be cheaper than one app."
    ]
    assert run(prices, ["zepto", "jiomart"], include_split=False).explanation[1:] == []


def test_split_low_confidence_not_shown() -> None:
    c = ctx()
    cart = [CartLine(p, 1, p) for p in SPLIT_PRICES]
    res = compare(cart, ["zepto", "jiomart"], rules(c), c, lookup(SPLIT_PRICES, conf=0.5))  # type: ignore[arg-type]
    assert all(o.kind == "single" for o in res.options)
    assert "uncertain" in res.explanation[-1]


def test_dmart_below_min_order_excluded_with_reason() -> None:
    res = run({"x": {"dmart_ready": 30000, "zepto": 31000}}, ["dmart_ready", "zepto"])
    assert [o.platforms[0] for o in res.options] == ["zepto", "dmart_ready"]
    dmart = res.options[1]
    assert dmart.rank is None and dmart.excluded_reason == "below_min_order"
    assert (
        dmart.explanation[0]
        == "DMart Ready not ranked: below the minimum order of ₹500 (cart ₹300)."
    )
    assert dmart.nudges == []


def test_missing_item_penalty() -> None:
    prices = {"a": {"blinkit": 30000, "zepto": 30000}, "b": {"zepto": 5000}}
    res = run(prices, ["blinkit", "zepto"])
    blinkit = next(o for o in res.options if o.platforms == ["blinkit"])
    assert blinkit.missing == ["b"] and blinkit.penalty_paise == 5000
    assert blinkit.total_expected == 30000 + 900 + 5000
    assert any("Not available: b" in line for line in blinkit.explanation)
    assert blinkit.confidence == 0.5  # half the lines priced


def test_substitution_flag() -> None:
    c = ctx()
    cart = [CartLine("milk", 2, "Amul Taaza 500 ml")]

    def subs(pid: str, platform: str) -> list[SubstituteQuote]:
        q = PriceQuote(2600, NOW, 0.9)
        return (
            [SubstituteQuote("md-milk", "Mother Dairy Toned 500 ml", q)]
            if platform == "zepto"
            else []
        )

    pc = price_cart_on_platform(cart, "zepto", lookup({}), subs, NOW)
    assert pc.substituted == ["milk"] and pc.missing == []
    assert pc.lines[0].substitute_product_id == "md-milk" and pc.subtotal_paise == 5200
    res = compare(cart, ["zepto"], rules(c), c, lookup({}), subs)  # type: ignore[arg-type]
    assert res.options[0].substituted == ["milk"]
    assert any("similar item (not identical)" in x for x in res.options[0].explanation)


def test_stale_and_out_of_stock_prices_ignored() -> None:
    assert freshness(NOW - timedelta(minutes=90), NOW, 180) == 0.75
    assert freshness(NOW - timedelta(minutes=181), NOW, 180) is None
    cart = [CartLine("a", 1)]
    stale = price_cart_on_platform(
        cart, "zepto", lookup({"a": {"zepto": 100}}, age_min=200), None, NOW
    )
    assert stale.missing == ["a"]
    oos = price_cart_on_platform(
        cart, "zepto", lambda p, pl: PriceQuote(100, NOW, 1.0, in_stock=False), None, NOW
    )
    assert oos.missing == ["a"]
    half = price_cart_on_platform(
        cart, "zepto", lookup({"a": {"zepto": 100}}, age_min=180, conf=0.8), None, NOW
    )
    assert half.confidence == 0.4


def test_deterministic_tie_breaking() -> None:
    prices = {"x": {"jiomart": 30000, "flipkart_minutes": 30000, "amazon_now": 30000}}
    orders = {
        tuple(o.platforms[0] for o in run(prices, plats).options)
        for plats in (
            ["jiomart", "flipkart_minutes", "amazon_now"],
            ["amazon_now", "jiomart", "flipkart_minutes"],
        )
    }
    # Same total and confidence on every platform: the platform id breaks the tie.
    assert orders == {("amazon_now", "flipkart_minutes", "jiomart")}


def test_no_rules_and_unavailable_excluded() -> None:
    c = ctx()
    cart = [CartLine("x", 1)]
    singles = best_single(
        cart, ["zepto", "blinkit"], {"zepto": rules(c)["zepto"]}, c, lookup({"x": {"zepto": 100}})
    )  # type: ignore[dict-item]
    reasons = {o.platforms[0]: o.excluded_reason for o in singles}
    assert reasons == {"zepto": None, "blinkit": "no_fee_rules"}
    res = run({"x": {"zepto": 100}}, ["zepto", "blinkit"])
    assert res.options[-1].excluded_reason == "not_available"


def test_time_and_membership_nudges() -> None:
    res = run({"x": {"blinkit": 50000}}, ["blinkit"], ctx("22:15"))
    assert "Blinkit: Late night fee applies after 23:00" in res.options[0].nudges
    res = run({"x": {"zepto": 15000}}, ["zepto"])
    assert "With Zepto Club this would be ₹150" in res.options[0].nudges
    res = run({"x": {"zepto": 15000}}, ["zepto"], ctx(memberships=frozenset({"zepto_club"})))
    assert res.options[0].total_expected == 15000 and res.options[0].nudges == []
    res = run({"x": {"blinkit": 17000}}, ["blinkit"])
    assert "Add ₹29 to remove the ₹30 delivery fee" in res.options[0].nudges


def test_benchmark_30_lines_8_platforms_under_300ms() -> None:
    platforms = [p.value for p in PlatformId]
    prices = {
        f"p{i}": {
            pl: 2000 + ((i * 37 + j * 53) % 900) for j, pl in enumerate(platforms) if (i + j) % 7
        }
        for i in range(30)
    }
    c = ctx()
    rs = rules(c)
    cart = [CartLine(pid, 1 + i % 3) for i, pid in enumerate(prices)]
    lk = lookup(prices)
    compare(cart, platforms, rs, c, lk)  # type: ignore[arg-type]  # warm-up
    t0 = clock.perf_counter()
    res = compare(cart, platforms, rs, c, lk)  # type: ignore[arg-type]
    elapsed = clock.perf_counter() - t0
    assert res.options and elapsed < 0.3, f"{elapsed * 1000:.0f} ms"


def test_demo(capsys: pytest.CaptureFixture[str]) -> None:
    fixture = Path(__file__).resolve().parents[2] / "fixtures" / "cart_bangalore.json"
    out = demo_run(json.loads(fixture.read_text()), now=NOW)
    assert out.startswith("Cart of 6 items") and "#1 " in out and "Rule versions:" in out
    assert demo_main([str(fixture)]) == 0 and "#1" in capsys.readouterr().out
    assert demo_main([]) == 2
