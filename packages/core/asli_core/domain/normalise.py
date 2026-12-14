"""Product text normalisation: quantities, titles, canonical keys and unit prices.

Quantities are expressed in base units: grams (g), millilitres (ml) or pieces (pcs).
`net_qty` is the quantity of ONE pack; `pack_count` is how many packs are sold together.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from asli_core.domain.enums import Unit

# Devanagari and other Unicode decimal digits -> ASCII.
_DEVANAGARI = str.maketrans("०१२३४५६७८९", "0123456789")

# unit token -> (base unit, multiplier to base)
_UNITS: dict[str, tuple[Unit, Decimal]] = {}
for _tok in ("g", "gm", "gms", "gr", "grm", "grms", "gram", "grams", "gramme", "grammes", "ग्राम"):
    _UNITS[_tok] = (Unit.G, Decimal(1))
for _tok in ("kg", "kgs", "kilo", "kilos", "kilogram", "kilograms", "किलो", "किग्रा"):
    _UNITS[_tok] = (Unit.G, Decimal(1000))
for _tok in ("mg",):
    _UNITS[_tok] = (Unit.G, Decimal("0.001"))
for _tok in ("ml", "mls", "millilitre", "millilitres", "milliliter", "milliliters", "मिली"):
    _UNITS[_tok] = (Unit.ML, Decimal(1))
for _tok in ("l", "ltr", "ltrs", "lt", "litre", "litres", "liter", "liters", "लीटर"):
    _UNITS[_tok] = (Unit.ML, Decimal(1000))
for _tok in (
    "pc",
    "pcs",
    "piece",
    "pieces",
    "n",
    "nos",
    "no",
    "unit",
    "units",
    "count",
    "ct",
    "pack",  # "6 pack" (a count when it follows a number)
    "sachet",
    "sachets",
    "bar",
    "bars",
    "egg",
    "eggs",
    "pouch",
    "pouches",
    "रोल",
    "पीस",
):
    _UNITS[_tok] = (Unit.PCS, Decimal(1))
_UNITS["dozen"] = (Unit.PCS, Decimal(12))
_UNITS["doz"] = (Unit.PCS, Decimal(12))

_NUM = r"(\d+(?:\.\d+)?|\.\d+)"
_UNIT_ALT = "|".join(sorted((re.escape(u) for u in _UNITS), key=len, reverse=True))
# A number followed by a unit; the unit must end at a non-letter boundary.
_QTY_RE = re.compile(rf"{_NUM}\s*({_UNIT_ALT})(?![a-zऀ-ॿ])", re.IGNORECASE)
# "2 x 500 ml", "2x500ml", "2 * 500 g"
_MULTI_PREFIX_RE = re.compile(rf"(\d+)\s*[x×*]\s*{_NUM}\s*({_UNIT_ALT})(?![a-zऀ-ॿ])", re.IGNORECASE)
# "500 ml x 2", "500g x2"
_MULTI_SUFFIX_RE = re.compile(rf"{_NUM}\s*({_UNIT_ALT})\s*[x×*]\s*(\d+)(?![\d.])", re.IGNORECASE)
# "Pack of 3", "pack of 2", "set of 4", "combo of 2"
_PACK_OF_RE = re.compile(r"\b(?:pack|set|combo|box)\s+of\s+(\d+)\b", re.IGNORECASE)
# "(Pack of 6)" synonyms written as "6 x" with no unit after -> handled by pack-of only
_FREE_RE = re.compile(
    rf"{_NUM}\s*({_UNIT_ALT})\s*\+\s*{_NUM}\s*({_UNIT_ALT})\s*(?:free|extra)", re.IGNORECASE
)
_PCT_FREE_RE = re.compile(r"\d+\s*%\s*(?:extra|free)", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedQuantity:
    """Result of `parse_quantity`. Unpacks as `(net_qty, unit, pack_count)`."""

    net_qty: Decimal
    unit: Unit
    pack_count: int = 1
    flags: frozenset[str] = field(default_factory=frozenset)

    def __iter__(self) -> Iterator[object]:
        yield self.net_qty
        yield self.unit
        yield self.pack_count

    @property
    def total_qty(self) -> Decimal:
        return self.net_qty * self.pack_count


def _to_ascii_digits(text: str) -> str:
    text = text.translate(_DEVANAGARI)
    # Any other Unicode decimal digit (e.g. Bengali, Gujarati) -> ASCII.
    return "".join(
        str(unicodedata.decimal(ch)) if ch.isdigit() and not ch.isascii() else ch for ch in text
    )


def _dec(num: str) -> Decimal:
    try:
        return Decimal(num)
    except InvalidOperation as exc:  # pragma: no cover - regex only yields valid numbers
        raise ValueError(f"bad number {num!r}") from exc


def _base(num: str, unit_tok: str) -> tuple[Decimal, Unit]:
    unit, mult = _UNITS[unit_tok.lower()]
    return _normalise_decimal(_dec(num) * mult), unit


def _normalise_decimal(d: Decimal) -> Decimal:
    q = d.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    return q.normalize() if q != q.to_integral() else q.to_integral()


def _prep(text: str) -> str:
    t = _to_ascii_digits(text).lower()
    t = t.replace(",", "")  # "1,000 g"
    return re.sub(r"\s+", " ", t).strip()


def parse_quantity(text: str) -> ParsedQuantity:
    """Parse a pack/quantity description into base units.

    Examples: "500 ml" -> (500, ml, 1); "1 L" -> (1000, ml, 1); "2 x 500 ml" -> (500, ml, 2);
    "Pack of 3" -> (1, pcs, 3); "6 pcs" -> (6, pcs, 1);
    "500g + 100g free" -> (600, g, 1) flagged "bonus_free".
    Raises ValueError if no quantity can be found.
    """
    t = _prep(text)
    if not t:
        raise ValueError("empty quantity text")
    flags: set[str] = set()

    m = _FREE_RE.search(t)
    if m:
        a, ua = _base(m.group(1), m.group(2))
        b, ub = _base(m.group(3), m.group(4))
        if ua != ub:
            raise ValueError(f"mixed units in bonus quantity: {text!r}")
        flags.add("bonus_free")
        return ParsedQuantity(_normalise_decimal(a + b), ua, 1, frozenset(flags))

    if _PCT_FREE_RE.search(t):
        flags.add("percent_extra")  # "20% extra" - stated qty usually already includes it

    m = _MULTI_PREFIX_RE.search(t)
    if m:
        qty, unit = _base(m.group(2), m.group(3))
        return ParsedQuantity(qty, unit, int(m.group(1)), frozenset(flags))

    m = _MULTI_SUFFIX_RE.search(t)
    if m:
        qty, unit = _base(m.group(1), m.group(2))
        return ParsedQuantity(qty, unit, int(m.group(3)), frozenset(flags))

    pack = _PACK_OF_RE.search(t)
    pack_count = int(pack.group(1)) if pack else 1
    t_wo_pack = _PACK_OF_RE.sub(" ", t) if pack else t

    m = _QTY_RE.search(t_wo_pack)
    if m:
        qty, unit = _base(m.group(1), m.group(2))
        if pack and unit is Unit.PCS and pack_count > 1 and qty == pack_count:
            # "Pack of 6 (6 pcs)": the count is stated twice.
            return ParsedQuantity(qty, unit, 1, frozenset(flags))
        return ParsedQuantity(qty, unit, pack_count, frozenset(flags))

    if pack:
        return ParsedQuantity(Decimal(1), Unit.PCS, pack_count, frozenset(flags))

    raise ValueError(f"no quantity found in {text!r}")


# --- titles and keys ---------------------------------------------------------------------

MARKETING_WORDS = frozenset(
    {
        "new",
        "combo",
        "offer",
        "save",
        "saver",
        "value",
        "pack",
        "special",
        "deal",
        "best",
        "buy",
        "get",
        "free",
        "extra",
        "limited",
        "edition",
        "mega",
        "super",
        "promo",
    }
)
_PUNCT_RE = re.compile(r"[^\w\s%.\u0900-\u097f]+", re.UNICODE)


def norm_title(text: str) -> str:
    """Lowercase, strip punctuation and marketing words, collapse whitespace."""
    t = _to_ascii_digits(unicodedata.normalize("NFKC", text)).lower()
    t = _PUNCT_RE.sub(" ", t)
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", t)  # drop dots that are not decimal points
    words = [w for w in t.split() if w not in MARKETING_WORDS]
    return " ".join(words)


def _key_part(text: str | None) -> str:
    return norm_title(text or "").replace("|", " ").strip()


def norm_key(
    brand: str, variant: str | None, net_qty_base: Decimal | int, unit: Unit | str, pack_count: int
) -> str:
    """Stable canonical key, e.g. "amul|taaza toned milk|500|ml|1"."""
    qty = _normalise_decimal(Decimal(net_qty_base))
    return "|".join(
        [_key_part(brand), _key_part(variant), format(qty, "f"), Unit(unit).value, str(pack_count)]
    )


_PER = {Unit.G: Decimal(100), Unit.ML: Decimal(100), Unit.PCS: Decimal(1)}


def unit_price_paise(
    price_paise: int, net_qty: Decimal | int, unit: Unit | str, pack_count: int = 1
) -> int:
    """Price per 100 g / 100 ml / 1 pc, in paise (rounded half up)."""
    total = Decimal(net_qty) * pack_count
    if total <= 0:
        raise ValueError("quantity must be positive")
    per = _PER[Unit(unit)]
    value = Decimal(price_paise) * per / total
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def compact_quantity(net_qty: Decimal | int, unit: Unit | str, pack_count: int = 1) -> str:
    """Search-friendly quantity tokens: "500ml", "1l", "5kg", "2x500ml"."""
    u = Unit(unit)
    q = _normalise_decimal(Decimal(net_qty))
    tokens = [f"{format(q, 'f')}{u.value}"]
    if u is Unit.G and q >= 1000:
        tokens.append(f"{format(_normalise_decimal(q / 1000), 'f')}kg")
    if u is Unit.ML and q >= 1000:
        tokens.append(f"{format(_normalise_decimal(q / 1000), 'f')}l")
    if pack_count > 1:
        tokens.append(f"{pack_count}x{tokens[0]}")
    return " ".join(tokens)


_SPACED_QTY_RE = re.compile(rf"(\d+(?:\.\d+)?)\s+({_UNIT_ALT})\b")


def norm_query(text: str) -> str:
    """Normalise a search query: norm_title + glue numbers to units ("5 kg" -> "5kg")."""
    t = norm_title(text)
    return _SPACED_QTY_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}", t)
