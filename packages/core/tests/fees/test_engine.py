"""Table-driven fee engine tests against the seed configs in packages/fee-rules."""

import copy
import json
from datetime import UTC, datetime, time
from typing import Any

import pytest

from asli_core.domain import PlatformId
from asli_core.fees import (
    FeeContext,
    InvalidConfig,
    NoRuleSet,
    RuleSet,
    compute_fees,
    load_rule_sets,
    select_rule_set,
    validate_config,
)
from asli_core.fees.cli import main as cli_main
from asli_core.fees.engine import round_rupee
from asli_core.fees.loader import fee_rules_dir, iter_config_files

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
RULES = load_rule_sets()


def ctx(platform: str, t: str = "12:00", **kw: Any) -> FeeContext:
    h, m = (int(x) for x in t.split(":"))
    base: dict[str, Any] = {"pincode": "560034", "city": "Bengaluru"}
    base.update(kw)
    for k in ("conditions", "memberships", "user_flags"):
        if k in base:
            base[k] = frozenset(base[k])
    return FeeContext(platform_id=PlatformId(platform), local_time=time(h, m), **base)


def fees(
    platform: str, subtotal: int, t: str = "12:00", **kw: Any
) -> dict[str, tuple[int, int, int]]:
    c = ctx(platform, t, **kw)
    res = compute_fees(select_rule_set(RULES, c, NOW), subtotal, c)
    assert res.rule_set_version == "2026-11-15.1"
    return {line.fee_id: (line.min, line.expected, line.max) for line in res.lines if line.max > 0}


def total(platform: str, subtotal: int, t: str = "12:00", **kw: Any) -> tuple[int, int, int]:
    c = ctx(platform, t, **kw)
    res = compute_fees(select_rule_set(RULES, c, NOW), subtotal, c)
    return res.total_min, res.total_expected, res.total_max


# (platform, subtotal, time, kwargs, expected charged fee lines {id: (min, exp, max)})
CASES: list[tuple[str, int, str, dict[str, Any], dict[str, tuple[int, int, int]]]] = [
    # blinkit threshold edges
    ("blinkit", 19899, "12:00", {}, {"delivery": (3000,) * 3, "handling": (900,) * 3}),
    ("blinkit", 19900, "12:00", {}, {"handling": (900,) * 3}),
    ("blinkit", 19901, "12:00", {}, {"handling": (900,) * 3}),
    # small cart + delivery together
    (
        "blinkit",
        9899,
        "12:00",
        {},
        {"delivery": (3000,) * 3, "handling": (900,) * 3, "small_cart": (3000,) * 3},
    ),
    ("blinkit", 9900, "12:00", {}, {"delivery": (3000,) * 3, "handling": (900,) * 3}),
    (
        "blinkit",
        0,
        "12:00",
        {},
        {"delivery": (3000,) * 3, "handling": (900,) * 3, "small_cart": (3000,) * 3},
    ),
    # late night edges (23:00-05:00, end exclusive)
    ("blinkit", 50000, "22:59", {}, {"handling": (900,) * 3}),
    ("blinkit", 50000, "23:00", {}, {"handling": (900,) * 3, "late_night": (2500, 3300, 4000)}),
    ("blinkit", 50000, "00:00", {}, {"handling": (900,) * 3, "late_night": (2500, 3300, 4000)}),
    ("blinkit", 50000, "04:59", {}, {"handling": (900,) * 3, "late_night": (2500, 3300, 4000)}),
    ("blinkit", 50000, "05:00", {}, {"handling": (900,) * 3}),
    # rain: known, unknown, absent
    (
        "blinkit",
        50000,
        "12:00",
        {"conditions": {"rain"}},
        {"handling": (900,) * 3, "rain": (2000, 3300, 4500)},
    ),
    (
        "blinkit",
        50000,
        "12:00",
        {"conditions_unknown": True},
        {"handling": (900,) * 3, "rain": (0, 1000, 4500)},
    ),
    ("blinkit", 50000, "12:00", {"conditions": {"high_demand"}}, {"handling": (900,) * 3}),
    # zepto base, peak window, conditions, club
    ("zepto", 19899, "12:00", {}, {"delivery": (2500, 3000, 3500)}),
    ("zepto", 19900, "12:00", {}, {}),
    ("zepto", 25000, "19:29", {}, {}),
    ("zepto", 25000, "19:30", {}, {"delivery": (2500, 3000, 3500)}),
    ("zepto", 25000, "21:29", {}, {"delivery": (2500, 3000, 3500)}),
    ("zepto", 25000, "21:30", {}, {}),
    ("zepto", 32000, "20:00", {}, {"delivery": (0, 3000, 3500)}),
    ("zepto", 34000, "20:00", {}, {"delivery": (0, 0, 3500)}),
    ("zepto", 34900, "20:00", {}, {}),
    ("zepto", 25000, "12:00", {"conditions": {"rain"}}, {"delivery": (2500, 3000, 3500)}),
    ("zepto", 25000, "12:00", {"conditions": {"high_demand"}}, {"delivery": (2500, 3000, 3500)}),
    ("zepto", 25000, "12:00", {"conditions_unknown": True}, {"delivery": (0, 900, 3500)}),
    ("zepto", 15000, "12:00", {"memberships": {"zepto_club"}}, {}),
    ("zepto", 9800, "12:00", {"memberships": {"zepto_club"}}, {"delivery": (2500, 3000, 3500)}),
    ("zepto", 15000, "20:00", {"memberships": {"zepto_club"}}, {}),
    # instamart GST on delivery + handling
    (
        "instamart",
        14899,
        "12:00",
        {},
        {"delivery": (3000,) * 3, "handling": (1200,) * 3, "gst": (756,) * 3},
    ),
    ("instamart", 14900, "12:00", {}, {"handling": (1200,) * 3, "gst": (216,) * 3}),
    (
        "instamart",
        9000,
        "12:00",
        {},
        {
            "delivery": (3000,) * 3,
            "handling": (1200,) * 3,
            "small_cart": (2000,) * 3,
            "gst": (756,) * 3,
        },
    ),
    (
        "instamart",
        14000,
        "12:00",
        {"memberships": {"swiggy_one"}},
        {"delivery": (3000,) * 3, "handling": (1200,) * 3, "gst": (756,) * 3},
    ),
    # amazon now / prime
    ("amazon_now", 14000, "12:00", {}, {"delivery": (2500, 3300, 4000)}),
    ("amazon_now", 14900, "12:00", {}, {}),
    ("amazon_now", 12000, "12:00", {"memberships": {"amazon_prime"}}, {}),
    (
        "amazon_now",
        9000,
        "12:00",
        {"memberships": {"amazon_prime"}},
        {"delivery": (2500, 3300, 4000)},
    ),
    # flipkart minutes
    ("flipkart_minutes", 9899, "12:00", {}, {"delivery": (2500, 3300, 4000)}),
    ("flipkart_minutes", 9900, "12:00", {}, {}),
    # bb now
    (
        "bb_now",
        9000,
        "12:00",
        {},
        {"delivery": (2500, 3300, 4000), "handling": (800,) * 3, "small_cart": (1500,) * 3},
    ),
    ("bb_now", 20000, "12:00", {}, {"handling": (800,) * 3}),
    # jiomart
    ("jiomart", 19899, "12:00", {}, {"delivery": (2500, 3300, 4000)}),
    ("jiomart", 19900, "23:30", {"conditions_unknown": True}, {}),
    # dmart ready
    ("dmart_ready", 60000, "12:00", {}, {"delivery": (4900,) * 3}),
    ("dmart_ready", 60000, "12:00", {"user_flags": {"dmart_first3"}}, {}),
]


@pytest.mark.parametrize(("platform", "subtotal", "t", "kw", "expected"), CASES)
def test_fee_table(
    platform: str,
    subtotal: int,
    t: str,
    kw: dict[str, Any],
    expected: dict[str, tuple[int, int, int]],
) -> None:
    assert fees(platform, subtotal, t, **kw) == expected


def test_case_count() -> None:
    assert len(CASES) >= 40


def test_dmart_minimum_order_failure_and_pickup() -> None:
    c = ctx("dmart_ready")
    res = compute_fees(select_rule_set(RULES, c, NOW), 49999, c)
    assert not res.meets_min_order and res.min_order_paise == 50000 and res.pickup_available
    res = compute_fees(select_rule_set(RULES, c, NOW), 50000, c)
    assert res.meets_min_order


def test_threshold_gaps_and_totals() -> None:
    c = ctx("blinkit", "23:30")
    res = compute_fees(select_rule_set(RULES, c, NOW), 8900, c)
    assert res.threshold_gap_paise == {"delivery": 11000, "small_cart": 1000}
    assert (res.total_min, res.total_expected, res.total_max) == (9400, 10200, 10900)
    assert res.rule_set_version == "2026-11-15.1"
    assert all(line.reason for line in res.lines)
    assert total("zepto", 19899) == (2500, 3000, 3500)


def test_assumed_flags_propagate() -> None:
    c = ctx("zepto")
    res = compute_fees(select_rule_set(RULES, c, NOW), 10000, c)
    assert res.lines[0].assumed


# --- scope precedence ---


def _variant(
    platform: str, version: str, city: str = "*", pincodes: tuple[str, ...] = (), **changes: Any
) -> RuleSet:
    base = next(r for r in RULES if r.platform == platform)
    doc = base.config.model_dump(mode="json", exclude_none=True)
    doc.update({"version": version, "scope": {"city": city, "pincodes": list(pincodes)}, **changes})
    return RuleSet(config=validate_config(doc), status="active", id=version)


def test_scope_precedence_pincode_city_national() -> None:
    city = _variant("blinkit", "2026-11-20.1", city="Bengaluru")
    pin = _variant("blinkit", "2026-11-21.1", pincodes=("560034",))
    sets = [*RULES, city, pin]
    assert select_rule_set(sets, ctx("blinkit"), NOW).version == "2026-11-21.1"
    assert select_rule_set(sets, ctx("blinkit", pincode="560001"), NOW).version == "2026-11-20.1"
    assert (
        select_rule_set(sets, ctx("blinkit", city="Mumbai", pincode="400001"), NOW).version
        == "2026-11-15.1"
    )


def test_selection_skips_inactive_future_and_retired() -> None:
    future = _variant("blinkit", "2027-01-01.1", effective_from="2027-01-01T00:00:00+05:30")
    draft = _variant("blinkit", "2026-11-30.1").model_copy(update={"status": "draft"})
    retired = _variant("blinkit", "2026-11-29.1").model_copy(update={"effective_to": NOW})
    assert (
        select_rule_set([*RULES, future, draft, retired], ctx("blinkit"), NOW).version
        == "2026-11-15.1"
    )
    with pytest.raises(NoRuleSet):
        select_rule_set([future, draft], ctx("blinkit"), NOW)


def test_percentage_fee_with_cap() -> None:
    rs = _variant(
        "jiomart",
        "2026-11-22.1",
        fees=[
            {
                "id": "platform",
                "type": "percentage",
                "label": "Platform fee",
                "category": "platform",
                "rate_bp": 200,
                "cap_paise": 1500,
            }
        ],
    )
    c = ctx("jiomart")
    assert [(x.min, x.max) for x in compute_fees(rs, 50000, c).lines] == [(1000, 1000)]
    assert [(x.min, x.max) for x in compute_fees(rs, 100000, c).lines] == [(1500, 1500)]


def test_membership_amount_override() -> None:
    rs = _variant(
        "bb_now",
        "2026-11-23.1",
        membership_overrides=[{"membership": "other", "fee_id": "handling", "amount_paise": 0}],
    )
    c = ctx("bb_now", memberships={"other"})
    lines = {x.fee_id: x for x in compute_fees(rs, 50000, c).lines}
    assert lines["handling"].max == 0 and "other" in lines["handling"].reason


# --- schema ---


@pytest.mark.parametrize("path", list(iter_config_files()), ids=lambda p: p.parent.name)
def test_every_seed_config_validates(path: Any) -> None:
    cfg = validate_config(json.loads(path.read_text(encoding="utf-8")))
    assert cfg.platform == path.parent.name and cfg.version == path.stem
    assert "verify before launch" in cfg.source and cfg.notes


def test_all_platforms_have_configs() -> None:
    assert {r.platform for r in RULES} == {p.value for p in PlatformId}


@pytest.mark.parametrize(
    ("mutate", "msg"),
    [
        (lambda d: d.pop("fees"), "fees"),
        (lambda d: d.update(version="v1"), "version"),
        (lambda d: d["fees"][0].update(type="bogus"), "type"),
        (lambda d: d["fees"][0].pop("applies_below_paise"), "fees/0"),
        (lambda d: d["fees"].append(dict(d["fees"][0])), "unique"),
        (lambda d: d.update(gst={"applies_to": ["nope"], "rate_bp": 1800}), "unknown fee ids"),
        (lambda d: d["fees"][3].update(condition="snow"), "condition"),
    ],
)
def test_invalid_configs_rejected(mutate: Any, msg: str) -> None:
    doc = json.loads((fee_rules_dir() / "configs/blinkit/2026-11-15.1.json").read_text())
    doc = copy.deepcopy(doc)
    mutate(doc)
    with pytest.raises(InvalidConfig, match=msg):
        validate_config(doc)


def test_round_rupee() -> None:
    assert (round_rupee(3250), round_rupee(3249), round_rupee(990)) == (3300, 3200, 1000)


def test_cli(capsys: pytest.CaptureFixture[str]) -> None:
    assert (
        cli_main(
            [
                "--platform",
                "blinkit",
                "--subtotal",
                "8900",
                "--time",
                "23:30",
                "--pincode",
                "560034",
            ]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "2026-11-15.1" in out and "Late night fee" in out and "₹94–₹109" in out
    cli_main(
        [
            "--platform",
            "dmart_ready",
            "--subtotal",
            "100",
            "--flag",
            "dmart_first3",
            "--conditions",
            "rain",
            "--membership",
            "x",
            "--conditions-unknown",
        ]
    )
    assert "below minimum order" in capsys.readouterr().out
