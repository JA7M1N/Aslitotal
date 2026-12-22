"""Affiliate networks as config-driven link wrappers and postback parsers.

Nothing here encodes a programme's terms: the link template, publisher id and postback secret
come from settings, and which platforms have a live programme (and its payout notes) lives in
the `affiliate_programs` table. A network with no template configured never wraps a link.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal, Protocol
from urllib.parse import quote

from app.config import Settings

# Accepted names for each field, in priority order. Networks differ; extend here, not per call.
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "click_ref": ("sub_id", "subid", "subid1", "aff_sub", "click_ref"),
    "transaction_id": ("transaction_id", "txn_id", "order_id", "conversion_id"),
    "commission": ("commission", "payout", "earning", "commission_amount"),
    "order_amount": ("sale_amount", "order_amount", "amount"),
    "status": ("status", "conversion_status"),
}
STATUS_MAP = {
    "pending": "pending",
    "approved": "approved",
    "confirmed": "approved",
    "validated": "approved",
    "paid": "paid",
    "rejected": "rejected",
    "declined": "rejected",
    "cancelled": "rejected",
    "canceled": "rejected",
}


@dataclass(frozen=True)
class Conversion:
    click_ref: str
    transaction_id: str
    amount_paise: int  # our commission
    order_amount_paise: int | None
    status: str


class PostbackError(ValueError):
    """The postback is unauthenticated or malformed."""


class AffiliateNetwork(Protocol):
    name: str

    @property
    def configured(self) -> bool: ...

    def wrap(self, url: str, sub_id: str) -> str: ...

    def verify(self, raw_body: bytes, params: dict[str, str], headers: dict[str, str]) -> None: ...

    def parse_postback(self, params: dict[str, str]) -> Conversion | None: ...


def rupees_to_paise(value: str | None) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        d = Decimal(str(value).replace(",", "").replace("₹", "").strip())
    except InvalidOperation as e:
        raise PostbackError(f"not an amount: {value!r}") from e
    if d < 0:
        raise PostbackError("negative amount")
    return int((d * 100).to_integral_value(rounding=ROUND_HALF_UP))


def _field(params: dict[str, str], name: str) -> str | None:
    for alias in FIELD_ALIASES[name]:
        v = params.get(alias)
        if v not in (None, ""):
            return str(v).strip()
    return None


@dataclass
class TemplateNetwork:
    """A network whose links are `template.format(url=..., publisher_id=..., sub_id=...)`."""

    name: str
    template: str
    publisher_id: str
    secret: str
    auth: Literal["secret", "hmac"] = "secret"

    @property
    def configured(self) -> bool:
        return bool(self.template and self.publisher_id)

    def wrap(self, url: str, sub_id: str) -> str:
        if not self.configured:
            return url
        return (
            self.template.replace("{url}", quote(url, safe=""))
            .replace("{publisher_id}", quote(self.publisher_id, safe=""))
            .replace("{sub_id}", quote(sub_id, safe=""))
        )

    def verify(self, raw_body: bytes, params: dict[str, str], headers: dict[str, str]) -> None:
        if not self.secret:
            raise PostbackError(f"{self.name} postbacks are not configured")
        if self.auth == "hmac":
            given = headers.get("x-signature", "").removeprefix("sha256=")
            want = hmac.new(self.secret.encode(), raw_body, hashlib.sha256).hexdigest()
        else:
            given = headers.get("x-postback-secret") or params.get("secret", "")
            want = self.secret
        if not given or not hmac.compare_digest(given, want):
            raise PostbackError("bad postback signature")

    def parse_postback(self, params: dict[str, str]) -> Conversion | None:
        click_ref = _field(params, "click_ref")
        txn = _field(params, "transaction_id")
        if not click_ref or not txn:
            return None
        commission = rupees_to_paise(_field(params, "commission")) or 0
        raw_status = (_field(params, "status") or "pending").lower()
        return Conversion(
            click_ref=click_ref[:64],
            transaction_id=txn[:120],
            amount_paise=commission,
            order_amount_paise=rupees_to_paise(_field(params, "order_amount")),
            status=STATUS_MAP.get(raw_status, "pending"),
        )


class CuelinksNetwork(TemplateNetwork):
    pass


class EarnKaroNetwork(TemplateNetwork):
    pass


def registry(s: Settings) -> dict[str, TemplateNetwork]:
    return {
        "cuelinks": CuelinksNetwork(
            "cuelinks",
            s.cuelinks_link_template,
            s.cuelinks_publisher_id,
            s.cuelinks_postback_secret,
            s.cuelinks_postback_auth,
        ),
        "earnkaro": EarnKaroNetwork(
            "earnkaro",
            s.earnkaro_link_template,
            s.earnkaro_publisher_id,
            s.earnkaro_postback_secret,
            s.earnkaro_postback_auth,
        ),
    }


NETWORKS = ("cuelinks", "earnkaro")
