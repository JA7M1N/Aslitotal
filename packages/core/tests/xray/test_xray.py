from asli_core.fees import load_rule_sets
from asli_core.parsing.models import ParsedCheckout, ParsedFee, ParsedItem
from asli_core.xray import clock, content, xray

RULES = {rs.config.platform: rs.config for rs in load_rule_sets()}


def checkout(item_total: int, *fees: tuple[str, int, bool]) -> ParsedCheckout:
    return ParsedCheckout(
        platform_id="blinkit",
        items=[ParsedItem(title="x", line_total_paise=item_total)],
        item_total_paise=item_total,
        fees=[
            ParsedFee(fee_type=t, label_raw=t.title(), amount_paise=a, waived=w) for t, a, w in fees
        ],  # type: ignore[arg-type]
    )


def test_content_covers_every_fee_type() -> None:
    types = {
        "delivery",
        "handling",
        "small_cart",
        "rain",
        "late_night",
        "surge",
        "platform",
        "packaging",
        "gst",
        "other",
    }
    assert types <= set(content())
    for v in content().values():
        assert v["what_it_is"] and v["how_to_avoid"]


def test_delivery_avoidable_when_gap_at_most_50() -> None:
    # Zepto: free delivery from ₹199.
    x = xray(checkout(17600, ("delivery", 3000, False)), RULES["zepto"])
    (d,) = x.explanations
    assert d.avoidable and d.how_to_avoid == "Add ₹23 to remove the delivery fee."
    assert x.avoidable_total_paise == 3000 and x.fees_paid_paise == 3000
    assert x.fee_pct_of_cart == 17.0

    far = xray(checkout(10000, ("delivery", 3000, False)), RULES["zepto"]).explanations[0]
    assert not far.avoidable and far.how_to_avoid == "Free delivery above ₹199."

    unknown = xray(checkout(17600, ("delivery", 3000, False)), None).explanations[0]
    assert not unknown.avoidable


def test_late_night_and_small_cart_and_unavoidable() -> None:
    x = xray(
        checkout(
            8000,
            ("late_night", 3000, False),
            ("small_cart", 3000, False),
            ("handling", 900, False),
            ("rain", 1500, False),
            ("delivery", 2500, True),
        ),
        RULES["blinkit"],
    )
    by = {e.fee_type: e for e in x.explanations}
    assert set(by) == {"late_night", "small_cart", "handling", "rain"}  # waived fee left out
    assert by["late_night"].avoidable and by["late_night"].how_to_avoid == "Order before 11 PM."
    assert by["small_cart"].avoidable
    assert by["small_cart"].how_to_avoid == "Add items to cross ₹99 (only ₹19 more)."
    assert not by["handling"].avoidable and not by["rain"].avoidable
    assert x.avoidable_total_paise == 6000 and x.fees_paid_paise == 8400


def test_unknown_type_and_no_items() -> None:
    p = ParsedCheckout(fees=[ParsedFee(fee_type="other", label_raw="Misc", amount_paise=500)])
    x = xray(p)
    assert x.item_total_paise is None and x.fee_pct_of_cart is None
    assert x.explanations[0].what_it_is.startswith("Another charge")
    no_total = ParsedCheckout(items=[ParsedItem(title="a", line_total_paise=1000)])
    assert xray(no_total).item_total_paise == 1000


def test_clock() -> None:
    assert [clock(t) for t in ("23:00", "22:30", "00:15", "12:00")] == [
        "11 PM",
        "10:30 PM",
        "12:15 AM",
        "12 PM",
    ]
