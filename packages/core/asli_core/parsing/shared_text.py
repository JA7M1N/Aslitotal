"""Pull a product title, pack and price out of text shared from a shopping app.

Typical inputs:
  "Check out Amul Taaza Toned Milk 500 ml on Zepto for ₹29 https://www.zeptonow.com/pn/..."
  "Aashirvaad Atta 5 kg - Rs. 249 | Blinkit https://blinkit.com/prn/..."
Only facts are kept (title, pack, price, platform). The URL itself is never fetched.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from asli_core.domain import PlatformId
from asli_core.parsing.redact import redact_lines

URL_RE = re.compile(r"https?://\S+", re.I)
PRICE_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.I)
HOSTS: dict[str, PlatformId] = {
    "blinkit.com": PlatformId.BLINKIT,
    "zepto.com": PlatformId.ZEPTO,
    "zeptonow.com": PlatformId.ZEPTO,
    "swiggy.com": PlatformId.INSTAMART,
    "flipkart.com": PlatformId.FLIPKART_MINUTES,
    "bigbasket.com": PlatformId.BB_NOW,
    "amazon.in": PlatformId.AMAZON_NOW,
    "amzn.in": PlatformId.AMAZON_NOW,
    "jiomart.com": PlatformId.JIOMART,
    "dmart.in": PlatformId.DMART_READY,
}
NAMES: dict[str, PlatformId] = {
    "blinkit": PlatformId.BLINKIT,
    "zepto": PlatformId.ZEPTO,
    "instamart": PlatformId.INSTAMART,
    "swiggy": PlatformId.INSTAMART,
    "flipkart minutes": PlatformId.FLIPKART_MINUTES,
    "flipkart": PlatformId.FLIPKART_MINUTES,
    "bigbasket": PlatformId.BB_NOW,
    "bb now": PlatformId.BB_NOW,
    "amazon": PlatformId.AMAZON_NOW,
    "jiomart": PlatformId.JIOMART,
    "dmart": PlatformId.DMART_READY,
}
BOILERPLATE = re.compile(
    r"\b(check out|checkout|look at|i found|found this|buy|shop now|order now|get it|"
    r"available|only|now|for|at|on|via|from|in|this|deal|price|mrp)\b",
    re.I,
)


@dataclass(frozen=True)
class SharedProduct:
    title: str
    price_paise: int | None
    platform_id: PlatformId | None


def _platform(text: str, urls: list[str]) -> PlatformId | None:
    for u in urls:
        host = (urlsplit(u).hostname or "").lower()
        for h, pid in HOSTS.items():
            if host == h or host.endswith("." + h):
                return pid
    low = text.lower()
    for name, pid in NAMES.items():  # longest names first in the dict order above
        if re.search(rf"\b{re.escape(name)}\b", low):
            return pid
    return None


def extract_shared(text: str, pincode: str | None = None) -> SharedProduct:
    (clean,) = redact_lines([text[:2000]], pincode or "")
    urls = URL_RE.findall(clean)
    platform = _platform(clean, urls)
    body = URL_RE.sub(" ", clean)
    m = PRICE_RE.search(body)
    price = None
    if m:
        price = round(float(m.group(1).replace(",", "")) * 100)
        body = body[: m.start()] + " " + body[m.end() :]
    for name in NAMES:
        body = re.sub(rf"\b{re.escape(name)}\b", " ", body, flags=re.I)
    body = BOILERPLATE.sub(" ", body)
    body = re.sub(r"[|•·:!?\-–—]+", " ", body)
    title = re.sub(r"\s+", " ", body).strip(" ,.")
    return SharedProduct(title=title[:200], price_paise=price, platform_id=platform)
