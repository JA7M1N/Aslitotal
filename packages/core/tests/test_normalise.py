from decimal import Decimal

import pytest

from asli_core.domain import Unit
from asli_core.domain.normalise import (
    ParsedQuantity,
    compact_quantity,
    norm_key,
    norm_query,
    norm_title,
    parse_quantity,
    unit_price_paise,
)

G, ML, PCS = Unit.G, Unit.ML, Unit.PCS


@pytest.mark.parametrize(
    ("text", "qty", "unit", "packs"),
    [
        ("500 ml", "500", ML, 1),
        ("500ml", "500", ML, 1),
        ("500 ML", "500", ML, 1),
        ("1 L", "1000", ML, 1),
        ("1L", "1000", ML, 1),
        ("1.5 L", "1500", ML, 1),
        ("1 ltr", "1000", ML, 1),
        ("2 Litres", "2000", ML, 1),
        ("750 mL", "750", ML, 1),
        ("1kg", "1000", G, 1),
        ("1 Kg", "1000", G, 1),
        ("5 kg", "5000", G, 1),
        ("2.5kg", "2500", G, 1),
        ("0.5 kg", "500", G, 1),
        ("500g", "500", G, 1),
        ("500 gm", "500", G, 1),
        ("200 gms", "200", G, 1),
        ("100 grams", "100", G, 1),
        ("1,000 g", "1000", G, 1),
        ("250 mg", "0.25", G, 1),
        ("2 x 500 ml", "500", ML, 2),
        ("2x500ml", "500", ML, 2),
        ("2 X 500 ML", "500", ML, 2),
        ("3 × 1 L", "1000", ML, 3),
        ("4 * 100 g", "100", G, 4),
        ("500 ml x 2", "500", ML, 2),
        ("100g x 6", "100", G, 6),
        ("Pack of 3", "1", PCS, 3),
        ("pack of 2 - 200 g each", "200", G, 2),
        ("Set of 4", "1", PCS, 4),
        ("Pack of 6 (6 pcs)", "6", PCS, 1),
        ("6 pcs", "6", PCS, 1),
        ("6 Pieces", "6", PCS, 1),
        ("1 pc", "1", PCS, 1),
        ("12 N", "12", PCS, 1),
        ("10 nos", "10", PCS, 1),
        ("1 dozen", "12", PCS, 1),
        ("30 eggs", "30", PCS, 1),
        ("6 pack", "6", PCS, 1),
        ("Amul Taaza Toned Milk 500 ml", "500", ML, 1),
        ("Aashirvaad Shudh Chakki Atta 5 kg", "5000", G, 1),
        ("Maggi 2-Minute Masala Noodles 70 g", "70", G, 1),
        ("५०० ग्राम", "500", G, 1),
        ("१ लीटर", "1000", ML, 1),
        ("५ किलो", "5000", G, 1),
        ("१२ पीस", "12", PCS, 1),
        ("Surf Excel 1 kg (20% extra)", "1000", G, 1),
    ],
)
def test_parse_quantity(text: str, qty: str, unit: Unit, packs: int) -> None:
    net_qty, got_unit, pack_count = parse_quantity(text)
    assert (net_qty, got_unit, pack_count) == (Decimal(qty), unit, packs)


def test_bonus_free_is_summed_and_flagged() -> None:
    p = parse_quantity("500g + 100g free")
    assert tuple(p) == (Decimal(600), G, 1)
    assert "bonus_free" in p.flags
    assert parse_quantity("1 L + 200 ml FREE").net_qty == Decimal(1200)


def test_percent_extra_flag() -> None:
    assert "percent_extra" in parse_quantity("Surf Excel 1 kg (20% extra)").flags


def test_bonus_mixed_units_rejected() -> None:
    with pytest.raises(ValueError, match="mixed units"):
        parse_quantity("500 g + 100 ml free")


@pytest.mark.parametrize("text", ["", "   ", "Amul Butter", "Fresh paneer (approx)"])
def test_parse_quantity_unparseable(text: str) -> None:
    with pytest.raises(ValueError):
        parse_quantity(text)


def test_parsed_quantity_total() -> None:
    p = ParsedQuantity(Decimal(500), ML, 2)
    assert p.total_qty == Decimal(1000)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Amul Taaza Toned Milk", "amul taaza toned milk"),
        ("NEW! Maggi 2-Minute Noodles (Combo Offer)", "maggi 2 minute noodles"),
        ("  Tata   Salt,  Iodised  ", "tata salt iodised"),
        ("Britannia Good Day - Save 10%", "britannia good day 10%"),
        ("Fortune Sunlite Refined Oil 1.5 L.", "fortune sunlite refined oil 1.5 l"),
        ("अमूल दूध ५०० मिली", "अमूल दूध 500 मिली"),
    ],
)
def test_norm_title(raw: str, expected: str) -> None:
    assert norm_title(raw) == expected


def test_norm_key_is_stable() -> None:
    a = norm_key("Amul", "Taaza Toned", Decimal("500.000"), "ml", 1)
    b = norm_key("AMUL", "taaza toned!", 500, Unit.ML, 1)
    assert a == b == "amul|taaza toned|500|ml|1"
    assert norm_key("Tata", None, Decimal("0.25"), G, 2) == "tata||0.25|g|2"
    assert norm_key("x|y", "a|b", 1, PCS, 1) == "x y|a b|1|pcs|1"


@pytest.mark.parametrize(
    ("price", "qty", "unit", "packs", "expected"),
    [
        (2900, 500, ML, 1, 580),  # Rs 29 / 500 ml -> Rs 5.80 per 100 ml
        (28500, 5000, G, 1, 570),  # Rs 285 / 5 kg -> Rs 5.70 per 100 g
        (5600, 500, ML, 2, 560),  # 2 x 500 ml for Rs 56
        (9000, 6, PCS, 1, 1500),  # Rs 90 / 6 pcs -> Rs 15 per pc
        (1000, 3, PCS, 1, 333),  # rounds half up
        (1001, 6, PCS, 1, 167),  # 166.83 -> 167
        (14, Decimal("70"), G, 1, 20),
    ],
)
def test_unit_price_paise(price: int, qty: int, unit: Unit, packs: int, expected: int) -> None:
    assert unit_price_paise(price, qty, unit, packs) == expected


def test_unit_price_rejects_zero_quantity() -> None:
    with pytest.raises(ValueError):
        unit_price_paise(100, 0, G)


def test_compact_quantity() -> None:
    assert compact_quantity(5000, G) == "5000g 5kg"
    assert compact_quantity(1000, ML) == "1000ml 1l"
    assert compact_quantity(500, ML, 2) == "500ml 2x500ml"
    assert compact_quantity(Decimal("1500"), ML) == "1500ml 1.5l"
    assert compact_quantity(6, PCS) == "6pcs"


def test_norm_query_glues_units() -> None:
    assert norm_query("Atta 5 kg") == "atta 5kg"
    assert norm_query("amul milk") == "amul milk"
    assert norm_query("milk 1 L") == "milk 1l"
