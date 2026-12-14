import pytest

from asli_core.domain import PlatformId
from asli_core.parsing import TextBlock, detect_platform, parse_checkout, parse_text
from asli_core.parsing.checkout import classify_fee, extract_amounts, group_lines
from asli_core.parsing.models import ParsedFee

from .fixtures import FIXTURES


def _exact(fx: dict, parsed) -> list[str]:  # type: ignore[no-untyped-def,type-arg]
    problems = []
    if parsed.item_total_paise != fx["item_total"]:
        problems.append(f"item_total {parsed.item_total_paise} != {fx['item_total']}")
    if len(parsed.items) != fx["items"]:
        problems.append(f"items {len(parsed.items)} != {fx['items']}")
    got_fees = [(f.fee_type, f.amount_paise, f.waived) for f in parsed.fees]
    if got_fees != fx["fees"]:
        problems.append(f"fees {got_fees} != {fx['fees']}")
    got_disc = [d.amount_paise for d in parsed.discounts]
    if got_disc != fx["discounts"]:
        problems.append(f"discounts {got_disc} != {fx['discounts']}")
    if parsed.grand_total_paise != fx["grand_total"]:
        problems.append(f"grand_total {parsed.grand_total_paise} != {fx['grand_total']}")
    if parsed.consistency_ok != fx["consistent"]:
        problems.append(f"consistency {parsed.consistency_ok} != {fx['consistent']}")
    if fx.get("membership") and parsed.membership_hint != fx["membership"]:
        problems.append(f"membership {parsed.membership_hint}")
    return problems


def test_fixture_count() -> None:
    assert len(FIXTURES) == 15


@pytest.mark.parametrize("fx", FIXTURES, ids=[f["name"] for f in FIXTURES])
def test_fixture_parses_exactly(fx: dict) -> None:  # type: ignore[type-arg]
    platform, _ = detect_platform([TextBlock(text=fx["text"])])
    expected = PlatformId(fx["platform"]) if fx["platform"] else None
    assert platform == expected
    parsed = parse_text(fx["text"], platform)
    assert _exact(fx, parsed) == []


def test_at_least_13_of_15_exact() -> None:
    ok = sum(
        1
        for fx in FIXTURES
        if not _exact(fx, parse_text(fx["text"], detect_platform([TextBlock(text=fx["text"])])[0]))
    )
    assert ok >= 13


def test_items_quantities() -> None:
    p = parse_text(FIXTURES[0]["text"], PlatformId.BLINKIT)
    milk = p.items[0]
    assert (milk.title, milk.qty, milk.unit_price_paise, milk.line_total_paise) == (
        "Amul Taaza Toned Fresh Milk 500 ml",
        2,
        2900,
        5800,
    )
    noodles = parse_text(FIXTURES[2]["text"]).items[0]
    assert noodles.qty == 2 and noodles.unit_price_paise == 1400
    assert noodles.title.startswith("Maggi")


def test_confidence_drops_when_inconsistent() -> None:
    good = parse_text(FIXTURES[0]["text"], PlatformId.BLINKIT)
    bad = parse_text(FIXTURES[12]["text"], PlatformId.ZEPTO)
    assert good.confidence >= 0.85
    assert bad.confidence < 0.5


def test_two_column_blocks_grouped_into_lines() -> None:
    blocks = [
        TextBlock(text="Item Total", bbox=(10, 100, 120, 20)),
        TextBlock(text="₹48", bbox=(300, 102, 40, 18)),
        TextBlock(text="Delivery Fee", bbox=(10, 130, 120, 20)),
        TextBlock(text="₹30", bbox=(300, 131, 40, 18)),
        TextBlock(text="To Pay", bbox=(10, 160, 80, 20)),
        TextBlock(text="₹78", bbox=(300, 159, 40, 20)),
        TextBlock(text="Lays 52 g", bbox=(10, 40, 120, 20)),
        TextBlock(text="₹48", bbox=(300, 41, 40, 18)),
    ]
    lines = [ln.text for ln in group_lines(blocks)]
    assert lines == ["Lays 52 g  ₹48", "Item Total  ₹48", "Delivery Fee  ₹30", "To Pay  ₹78"]
    parsed = parse_checkout(blocks, PlatformId.ZEPTO)
    assert parsed.consistency_ok and parsed.grand_total_paise == 7800


def test_amount_formats() -> None:
    assert extract_amounts("Total ₹1,234.50", allow_bare=False).values == [123450]
    assert extract_amounts("Rs. 30", allow_bare=False).values == [3000]
    assert extract_amounts("Rs 30", allow_bare=False).values == [3000]
    assert extract_amounts("INR 5", allow_bare=False).values == [500]
    assert extract_amounts("Coupon -₹50", allow_bare=False).values == [-5000]
    assert extract_amounts("Discount ₹-50", allow_bare=False).values == [-5000]
    assert extract_amounts("Delivery FREE", allow_bare=False).free
    assert extract_amounts("Delivery 30", allow_bare=False).values == []
    assert extract_amounts("Delivery 30", allow_bare=True).values == [3000]
    assert extract_amounts("Pack500", allow_bare=True).values == []


def test_fee_classification() -> None:
    assert classify_fee("Small cart charge") == "small_cart"
    assert classify_fee("Delivery Partner Fee") == "delivery"
    assert classify_fee("Late Night Fee") == "late_night"
    assert classify_fee("Bad weather fee") == "rain"
    assert classify_fee("Something else") is None


def test_detect_platform_unknown_and_ambiguous() -> None:
    assert detect_platform([TextBlock(text="nothing here")]) == (None, 0.0)
    pid, conf = detect_platform([TextBlock(text="Swiggy Instamart bill")])
    assert pid is PlatformId.INSTAMART and conf > 0.6
    _, mixed = detect_platform([TextBlock(text="zepto blinkit")])
    assert mixed < 0.5


def test_fee_charged_property() -> None:
    assert (
        ParsedFee(fee_type="delivery", label_raw="d", amount_paise=3000, waived=True).charged_paise
        == 0
    )


def test_reduced_fee_strike() -> None:
    p = parse_text("Item total ₹100\nDelivery fee ₹30 ₹15\nTo pay ₹115")
    assert [(f.amount_paise, f.waived) for f in p.fees] == [(1500, False)]
    assert p.consistency_ok


def test_empty_input() -> None:
    p = parse_checkout([])
    assert p.items == [] and p.grand_total_paise is None and not p.consistency_ok


def test_bad_synonyms_file(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from asli_core.parsing.checkout import fee_synonyms

    f = tmp_path / "s.yaml"
    f.write_text("bogus:\n  - x\n")
    with pytest.raises(ValueError, match="unknown fee type"):
        fee_synonyms(str(f))
