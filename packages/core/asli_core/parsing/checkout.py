"""Rule-based parser for quick-commerce cart / checkout / bill OCR text.

Input is already-redacted OCR blocks (text + bounding box). Blocks are grouped into visual
lines, then each line is classified as an item, a fee, a discount, the item total or the
grand total. A consistency check (item total + fees - discounts = grand total, within Rs 1)
decides whether the parse is trusted or sent to the admin review queue.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import cast, get_args

import yaml

from asli_core.domain import PlatformId
from asli_core.parsing.models import (
    FeeType,
    ParsedCheckout,
    ParsedDiscount,
    ParsedFee,
    ParsedItem,
    TextBlock,
)

TOLERANCE_PAISE = 100  # Rs 1

_MONEY_RE = re.compile(
    r"(?P<neg>-\s*)?(?:₹|rs\.?|inr)\s*(?P<neg2>-\s*)?(?P<num>\d[\d,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_BARE_TRAILING_RE = re.compile(r"(?P<neg>-\s*)?(?P<num>\d[\d,]*(?:\.\d{1,2})?)\s*$")
_FREE_RE = re.compile(r"\bfree\b", re.IGNORECASE)
_QTY_X_PRICE_RE = re.compile(r"(\d+)\s*[x×]\s*(?:₹|rs\.?)\s*(\d[\d,]*(?:\.\d{1,2})?)", re.I)
_QTY_PREFIX_RE = re.compile(r"^\s*(\d+)\s*[x×]\s+", re.I)
_QTY_LABEL_RE = re.compile(r"\bqty\s*[:.]?\s*(\d+)\b", re.I)

_SECTION_RE = re.compile(
    r"\b(bill details|bill summary|price details|payment summary|order summary|"
    r"payment details|bill)\b",
    re.I,
)
_GRAND_TOTAL = (
    "grand total",
    "to pay",
    "total payable",
    "amount payable",
    "net payable",
    "bill total",
    "order total",
    "total amount",
    "amount paid",
    "total paid",
    "paid",
    "total",
)
_ITEM_TOTAL = (
    "item total",
    "items total",
    "item subtotal",
    "sub total",
    "subtotal",
    "cart value",
)
_ITEM_TOTAL_EXACT = ("items", "item")
_DISCOUNT_WORDS = re.compile(
    r"\b(discount|coupon|saving|savings|saved|offer|cashback|promo|voucher)\b", re.I
)
_MEMBERSHIP_RE = re.compile(
    r"\b(zepto pass|zepto club|swiggy one|one lite|prime|bbstar|blinkit plus)\b", re.I
)

PLATFORM_KEYWORDS: dict[PlatformId, tuple[tuple[str, float], ...]] = {
    PlatformId.BLINKIT: (("blinkit", 3.0), ("grofers", 2.0), ("small cart charge", 0.5)),
    PlatformId.ZEPTO: (("zepto", 3.0), ("zepto pass", 1.0), ("zepto cafe", 1.0)),
    PlatformId.INSTAMART: (
        ("instamart", 3.0),
        ("swiggy", 2.5),
        ("swiggy one", 1.0),
        ("delivery partner fee", 0.5),
    ),
    PlatformId.FLIPKART_MINUTES: (("flipkart minutes", 3.0), ("flipkart", 2.0)),
    PlatformId.BB_NOW: (("bbnow", 3.0), ("bb now", 3.0), ("bigbasket", 2.5), ("bbstar", 1.0)),
    PlatformId.AMAZON_NOW: (("amazon now", 3.0), ("amazon", 1.5), ("prime", 0.5)),
    PlatformId.JIOMART: (("jiomart", 3.0),),
    PlatformId.DMART_READY: (("dmart ready", 3.0), ("dmart", 2.5)),
}


@lru_cache
def fee_synonyms(path: str | None = None) -> tuple[tuple[str, FeeType], ...]:
    """(phrase, fee_type) pairs, longest phrase first."""
    p = Path(path) if path else Path(__file__).with_name("fee_synonyms.yaml")
    data: dict[str, list[str]] = yaml.safe_load(p.read_text(encoding="utf-8"))
    valid = set(get_args(FeeType))
    pairs: list[tuple[str, FeeType]] = []
    for fee_type, phrases in data.items():
        if fee_type not in valid:
            raise ValueError(f"unknown fee type {fee_type!r} in {p}")
        pairs.extend((phrase.lower(), cast(FeeType, fee_type)) for phrase in phrases)
    return tuple(sorted(pairs, key=lambda t: len(t[0]), reverse=True))


def to_paise(num: str) -> int:
    return int((Decimal(num.replace(",", "")) * 100).to_integral_value())


# --- line grouping -----------------------------------------------------------------------


@dataclass
class Line:
    text: str
    y: float


def group_lines(blocks: Sequence[TextBlock]) -> list[Line]:
    """Merge blocks that sit on the same visual row (label left, amount right)."""
    rows: list[tuple[float, float, list[TextBlock]]] = []  # (y_center, height, blocks)
    for b in sorted(blocks, key=lambda b: (b.bbox[1] + b.bbox[3] / 2, b.bbox[0])):
        for piece in b.text.splitlines() or [""]:
            if not piece.strip():
                continue
            blk = TextBlock(text=piece, bbox=b.bbox)
            yc = blk.bbox[1] + blk.bbox[3] / 2
            h = max(blk.bbox[3], 1.0)
            multi_line = len(b.text.splitlines()) > 1
            if rows and not multi_line and abs(rows[-1][0] - yc) <= 0.6 * max(rows[-1][1], h):
                rows[-1][2].append(blk)
            else:
                rows.append((yc, h, [blk]))
    out = []
    for yc, _, blks in rows:
        text = "  ".join(x.text.strip() for x in sorted(blks, key=lambda x: x.bbox[0]))
        out.append(Line(text=text, y=yc))
    return out


# --- amounts ---------------------------------------------------------------------------


@dataclass
class Amounts:
    values: list[int]
    free: bool
    label: str


def extract_amounts(text: str, *, allow_bare: bool) -> Amounts:
    values: list[int] = []
    for m in _MONEY_RE.finditer(text):
        v = to_paise(m.group("num"))
        values.append(-v if (m.group("neg") or m.group("neg2")) else v)
    label = _MONEY_RE.sub(" ", text)
    if not values and allow_bare:
        bare = _BARE_TRAILING_RE.search(text)
        # A bare trailing number counts only if it is separated from the label.
        if bare and bare.start() > 0 and text[bare.start() - 1].isspace():
            v = to_paise(bare.group("num"))
            values.append(-v if bare.group("neg") else v)
            label = text[: bare.start()]
    free = bool(_FREE_RE.search(label))
    label = _FREE_RE.sub(" ", label)
    label = re.sub(r"[^\w\s&/%+()-]", " ", label)
    label = re.sub(r"\s+", " ", label).strip(" -:")
    return Amounts(values=values, free=free, label=label)


def _label_key(label: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", label.lower())).strip()


def _is_item_total(key: str) -> bool:
    return key in _ITEM_TOTAL_EXACT or _matches(key, _ITEM_TOTAL)


def _matches(key: str, phrases: Iterable[str]) -> bool:
    return any(re.search(rf"(^|\b){re.escape(p)}(\b|$)", key) for p in phrases)


def classify_fee(label: str) -> FeeType | None:
    key = _label_key(label)
    for phrase, fee_type in fee_synonyms():
        if re.search(rf"(^|\b){re.escape(phrase)}(\b|$)", key):
            return fee_type
    return None


# --- platform ----------------------------------------------------------------------------


def detect_platform(blocks: Sequence[TextBlock]) -> tuple[PlatformId | None, float]:
    text = " ".join(b.text for b in blocks).lower()
    scores: dict[PlatformId, float] = {}
    for pid, kws in PLATFORM_KEYWORDS.items():
        s = sum(w for kw, w in kws if re.search(rf"\b{re.escape(kw)}\b", text))
        if s:
            scores[pid] = s
    if not scores:
        return None, 0.0
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best, best_s = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    conf = min(0.99, best_s / (best_s + second + 1.0))
    return best, round(conf, 2)


# --- main parse --------------------------------------------------------------------------


def _parse_item(text: str, amounts: Amounts) -> ParsedItem | None:
    if not amounts.values or not amounts.label or amounts.values[-1] <= 0 or amounts.free:
        return None  # "free delivery above Rs 99" style banners are not items
    qty = 1
    unit: int | None = None
    title = amounts.label
    m = _QTY_X_PRICE_RE.search(text)
    if m:
        qty, unit = int(m.group(1)), to_paise(m.group(2))
        title = re.sub(r"\b\d+\s*[x×]\s*$", "", title).strip()
    else:
        mq = _QTY_PREFIX_RE.match(title) or _QTY_LABEL_RE.search(title)
        if mq:
            qty = int(mq.group(1))
            title = (
                _QTY_PREFIX_RE.sub("", title)
                if _QTY_PREFIX_RE.match(title)
                else _QTY_LABEL_RE.sub("", title)
            ).strip()
    total = amounts.values[-1]
    if unit is None and qty > 1 and total % qty == 0:
        unit = total // qty
    elif unit is None and qty == 1:
        unit = total
    title = re.sub(r"\s+", " ", title).strip(" -:")
    if len(title) < 2:
        return None
    return ParsedItem(title=title, qty=qty, unit_price_paise=unit, line_total_paise=total)


def parse_checkout(
    blocks: Sequence[TextBlock], platform: PlatformId | None = None
) -> ParsedCheckout:
    lines = group_lines(blocks)
    out = ParsedCheckout(platform_id=platform)
    in_summary = False
    unknown_summary_lines = 0

    for line in lines:
        text = line.text
        if (m := _MEMBERSHIP_RE.search(text)) and out.membership_hint is None:
            out.membership_hint = m.group(1).lower()
        if not in_summary and _SECTION_RE.search(text) and not _MONEY_RE.search(text):
            in_summary = True
            continue
        amounts = extract_amounts(text, allow_bare=in_summary)
        key = _label_key(amounts.label)
        if not key:
            continue

        if not in_summary and _is_item_total(key):
            in_summary = True
        if not in_summary:
            item = _parse_item(text, amounts)
            if item:
                out.items.append(item)
            continue

        if not amounts.values and not amounts.free:
            continue
        values = amounts.values
        if _is_item_total(key) and values:
            out.item_total_paise = abs(values[-1])
            continue
        if _DISCOUNT_WORDS.search(key) or (values and values[-1] < 0):
            if values:
                out.discounts.append(
                    ParsedDiscount(label_raw=amounts.label, amount_paise=abs(values[-1]))
                )
            continue
        fee_type = classify_fee(amounts.label)
        if fee_type is not None:
            out.fees.append(_fee(fee_type, amounts))
            continue
        if _matches(key, _GRAND_TOTAL) and values:
            out.grand_total_paise = values[-1]
            continue
        unknown_summary_lines += 1

    _finish(out, unknown_summary_lines)
    return out


def _fee(fee_type: FeeType, amounts: Amounts) -> ParsedFee:
    vals = [abs(v) for v in amounts.values]
    if amounts.free:
        return ParsedFee(
            fee_type=fee_type,
            label_raw=amounts.label,
            amount_paise=max(vals, default=0),
            waived=True,
        )
    if len(vals) >= 2 and vals[-1] < vals[-2]:
        # Struck-through original followed by the charged amount.
        if vals[-1] == 0:
            return ParsedFee(
                fee_type=fee_type, label_raw=amounts.label, amount_paise=vals[-2], waived=True
            )
        return ParsedFee(fee_type=fee_type, label_raw=amounts.label, amount_paise=vals[-1])
    amount = vals[-1] if vals else 0
    return ParsedFee(
        fee_type=fee_type, label_raw=amounts.label, amount_paise=amount, waived=amount == 0
    )


def _finish(out: ParsedCheckout, unknown_lines: int) -> None:
    if out.item_total_paise is None and out.items:
        out.item_total_paise = sum(i.line_total_paise for i in out.items)
    if out.item_total_paise is not None and out.grand_total_paise is not None:
        expected = (
            out.item_total_paise
            + out.fees_charged_paise
            - sum(d.amount_paise for d in out.discounts)
        )
        out.consistency_ok = abs(expected - out.grand_total_paise) <= TOLERANCE_PAISE
    conf = 0.9 if out.consistency_ok else 0.4
    if out.platform_id is None:
        conf -= 0.1
    if not out.items:
        conf -= 0.1
    conf -= min(0.2, 0.05 * unknown_lines)
    out.confidence = round(max(0.05, conf), 2)


def parse_text(text: str, platform: PlatformId | None = None) -> ParsedCheckout:
    """Convenience: parse plain text, one OCR line per text line."""
    blocks = [
        TextBlock(text=t, bbox=(0, i * 20.0, 300, 16)) for i, t in enumerate(text.splitlines())
    ]
    return parse_checkout(blocks, platform)
