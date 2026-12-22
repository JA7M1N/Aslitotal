import pytest

from asli_core.domain import PlatformId
from asli_core.parsing.shared_text import extract_shared


@pytest.mark.parametrize(
    ("text", "title", "price", "platform"),
    [
        (
            "Check out Amul Taaza Toned Milk 500 ml on Zepto for ₹29 "
            "https://www.zeptonow.com/pn/amul-taaza/pvid/123",
            "Amul Taaza Toned Milk 500 ml",
            2900,
            PlatformId.ZEPTO,
        ),
        (
            "Aashirvaad Shudh Chakki Atta 5 kg - Rs. 249 | Blinkit https://blinkit.com/prn/x/prid/9",
            "Aashirvaad Shudh Chakki Atta 5 kg",
            24900,
            PlatformId.BLINKIT,
        ),
        ("Tata Salt 1 kg ₹1,028.50", "Tata Salt 1 kg", 102850, None),
        (
            "Maggi Masala Noodles 4 x 70 g https://www.swiggy.com/instamart/item/1",
            "Maggi Masala Noodles 4 x 70 g",
            None,
            PlatformId.INSTAMART,
        ),
    ],
)
def test_extract_shared(
    text: str, title: str, price: int | None, platform: PlatformId | None
) -> None:
    got = extract_shared(text)
    assert got.title == title
    assert got.price_paise == price
    assert got.platform_id == platform


def test_shared_text_is_redacted() -> None:
    got = extract_shared("Amul Butter 100 g, call me on 98765 43210 or mail a.b@example.com")
    assert "98765" not in got.title and "example.com" not in got.title
