from decimal import Decimal

import pytest

from asli_core.domain.enums import Unit
from asli_core.domain.normalise import norm_key
from asli_core.matching import (
    AUTO_THRESHOLD,
    REVIEW_THRESHOLD,
    ListingIn,
    ProductRef,
    listing_features,
    match,
    rank_substitutes,
)
from asli_core.matching.embed import DIM, HashingEncoder, cosine, get_encoder
from asli_core.matching.features import canonical_brand, detect_brand
from asli_core.matching.fuzzy import score

from .evaluate import evaluate


def prod(
    pid: str,
    brand: str,
    name: str,
    variant: str | None,
    qty: int,
    unit: str,
    pack: int = 1,
    **kw: object,
) -> ProductRef:
    return ProductRef(pid, brand, name, variant, Decimal(qty), Unit(unit), pack, **kw)  # type: ignore[arg-type]


TAAZA_500 = prod("t500", "Amul", "Taaza Toned Milk", "toned", 500, "ml")
TAAZA_1L = prod("t1l", "Amul", "Taaza Toned Milk", "toned", 1000, "ml")
GOLD_500 = prod("g500", "Amul", "Gold Full Cream Milk", "full cream", 500, "ml")
MAGGI_1 = prod("m1", "Maggi", "2-Minute Masala Noodles", "masala", 70, "g")
MAGGI_4 = prod("m4", "Maggi", "2-Minute Masala Noodles", "masala", 70, "g", 4)


# --- features --------------------------------------------------------------------------------


def test_brand_aliases_including_hindi() -> None:
    assert detect_brand("अमूल taaza toned milk") == ("Amul", False)
    assert detect_brand("haldirams aloo bhujia")[0] == "Haldiram's"
    assert detect_brand("fresho toned milk") == ("fresho", True)
    assert canonical_brand("AMUL") == "Amul"
    assert canonical_brand("Unknown Co") == "Unknown Co"


def test_listing_features() -> None:
    f = listing_features("Amul Taaza Double Toned Milk 2 x 500 ml (Pouch)")
    assert f.brand == "Amul" and f.variants == {"fat": "double toned"}
    assert f.pack_count == 2 and f.total_qty == (Decimal(1000), Unit.ML)
    assert f.pack_type == "pouch" and not f.is_private_label
    assert listing_features("Some Snack").quantity is None


# --- verification case from the prompt ---------------------------------------------------------


def test_1l_does_not_auto_match_500ml() -> None:
    res = match(ListingIn("Amul Taaza Toned Milk 1 L", "blinkit"), [TAAZA_500])
    assert res.status == "none" and res.product_id is None
    res = match(ListingIn("Amul Taaza Toned Milk 1 L", "blinkit"), [TAAZA_500, TAAZA_1L])
    assert (res.status, res.product_id) == ("auto", "t1l")


# --- hard rules ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "product"),
    [
        ("Maggi 2-Minute Masala Noodles 4 x 70 g", MAGGI_1),  # pack + qty
        ("Maggi 2-Minute Masala Noodles 280 g", MAGGI_4),  # same total, pack differs
        ("Amul Taaza Toned Milk 2 x 500 ml", TAAZA_1L),
        ("Amul Gold Full Cream Milk 500 ml", TAAZA_500),  # fat
        ("Amul Taaza Double Toned Milk 500 ml", TAAZA_500),
        ("Maggi 2-Minute Tomato Noodles 70 g", MAGGI_1),  # flavour
        ("Fresho Toned Milk 500 ml", TAAZA_500),  # private label
        ("Mother Dairy Toned Milk 500 ml", TAAZA_500),  # brand
    ],
)
def test_never_auto(title: str, product: ProductRef) -> None:
    assert match(ListingIn(title, "bb_now"), [product]).status != "auto"


def test_pack_count_conflict_goes_to_review_not_auto() -> None:
    res = match(ListingIn("Maggi 2-Minute Masala Noodles 280 g"), [MAGGI_4])
    assert res.status == "review" and "hard rule blocks auto-match" in res.reasons


def test_quantity_over_10_percent_is_no_match() -> None:
    s = score(
        listing_features("Amul Taaza Toned Milk 440 ml"),
        listing_features("Amul Taaza Toned Milk 500 ml"),
    )
    assert not s.eligible and s.conflicts == ["quantity_mismatch"]
    res = match(ListingIn("Amul Taaza Toned Milk 450 ml"), [TAAZA_500])
    assert res.status == "review"  # within 10% but not equal -> never auto


def test_exact_norm_key_and_ean() -> None:
    keyed = prod(
        "k",
        "Amul",
        "Taaza Toned Milk",
        "toned",
        500,
        "ml",
        norm_key=norm_key("Amul", "taaza toned milk", 500, "ml", 1),
    )
    res = match(ListingIn("AMUL Taaza Toned Milk 500ml"), [keyed])
    assert res.status == "auto" and res.score == 1.0 and res.reasons[0] == "exact norm_key"
    with_ean = prod("e", "Amul", "Butter", "salted", 100, "g", ean="8901262010016")
    res = match(ListingIn("Butter pack 100g", ean="8901262010016"), [with_ean])
    assert (res.status, res.product_id, res.reasons[0]) == ("auto", "e", "exact ean")


def test_exact_key_still_obeys_hard_rules() -> None:
    keyed = prod(
        "k",
        "Amul",
        "Taaza Toned Milk",
        "toned",
        500,
        "ml",
        norm_key=norm_key("Amul", "taaza toned milk", 500, "ml", 1),
    )
    res = match(ListingIn("Amul Taaza Toned Milk 1 L"), [keyed])
    assert res.status == "none"


def test_thresholds() -> None:
    assert (REVIEW_THRESHOLD, AUTO_THRESHOLD) == (0.75, 0.92)
    res = match(ListingIn("Amul Gold Milk 500 ml"), [GOLD_500])
    assert REVIEW_THRESHOLD <= res.score < AUTO_THRESHOLD and res.status == "review"
    res = match(ListingIn("Amul Milk Powder Tin 500 g"), [GOLD_500])
    assert res.status == "none"
    assert match(ListingIn("anything"), []).status == "none"


def test_picks_best_candidate() -> None:
    res = match(ListingIn("Amul Gold Full Cream Milk 500ml"), [TAAZA_500, GOLD_500, TAAZA_1L])
    assert (res.status, res.product_id) == ("auto", "g500")


# --- eval set ------------------------------------------------------------------------------------


def test_eval_set_precision_and_hard_negatives() -> None:
    r = evaluate()
    assert sum(r.confusion.values()) >= 200
    assert r.precision >= 0.98, r.false_autos
    assert r.hard_violations == []
    assert r.recall >= 0.85, r.missed


# --- embeddings / substitutes ----------------------------------------------------------------


def test_hashing_encoder() -> None:
    enc = HashingEncoder()
    a, b, c = enc.encode(
        ["Amul Taaza Toned Milk 500ml", "amul taaza toned milk 500 ml", "Dettol Soap"]
    )
    assert len(a) == DIM and abs(cosine(a, a) - 1) < 1e-9
    assert cosine(a, b) > 0.8 > 0.3 > cosine(a, c)
    assert get_encoder().name == "hashing-v1"


def test_rank_substitutes() -> None:
    base = prod("a", "Amul", "Taaza Toned Milk", "toned", 500, "ml", category="dairy")
    cheap = prod("b", "Mother Dairy", "Toned Milk", "toned", 1000, "ml", category="dairy")
    pricey = prod("c", "Amul", "Gold", "full cream", 500, "ml", category="dairy")
    other = prod("d", "Tata", "Salt", None, 1000, "g", category="staples")
    out = rank_substitutes(base, [(pricey, 3500), (cheap, 5600), (other, 2800), (base, 2700)])
    assert [s.product.id for s in out] == ["b", "c"]
    assert out[0].unit_price_paise == 560 and not out[0].is_identical
