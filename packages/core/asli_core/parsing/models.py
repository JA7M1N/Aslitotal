"""Parsed checkout structures."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from asli_core.domain import PlatformId

FeeType = Literal[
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
]


class TextBlock(BaseModel):
    text: str
    bbox: tuple[float, float, float, float] = (0, 0, 0, 0)  # x, y, width, height


class ParsedItem(BaseModel):
    title: str
    qty: int = Field(ge=1, default=1)
    unit_price_paise: int | None = None
    line_total_paise: int


class ParsedFee(BaseModel):
    fee_type: FeeType
    label_raw: str
    amount_paise: int  # the stated fee; if waived, the struck-through/original amount
    waived: bool = False

    @property
    def charged_paise(self) -> int:
        return 0 if self.waived else self.amount_paise


class ParsedDiscount(BaseModel):
    label_raw: str
    amount_paise: int  # positive number subtracted from the bill


class ParsedCheckout(BaseModel):
    platform_id: PlatformId | None = None
    items: list[ParsedItem] = []
    item_total_paise: int | None = None
    fees: list[ParsedFee] = []
    discounts: list[ParsedDiscount] = []
    grand_total_paise: int | None = None
    membership_hint: str | None = None
    consistency_ok: bool = False
    confidence: float = 0.0
    method: Literal["rules", "llm"] = "rules"

    @property
    def fees_charged_paise(self) -> int:
        return sum(f.charged_paise for f in self.fees)
