"""Deterministic mock adapter for tests and local development.

Prices derive from hash(platform, product, pincode, date): stable within a day, different
across days, skewed per platform, with ~5% stock-outs. Never used in production.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime

from asli_core.domain import PlatformId
from asli_core.domain.normalise import norm_query
from asli_core.sources.base import SourceCapabilities, SourceItem

# Multiplier on the base price per platform (basis points). Purely synthetic.
PLATFORM_SKEW_BP: dict[PlatformId, int] = {
    PlatformId.BLINKIT: 10300,
    PlatformId.ZEPTO: 10000,
    PlatformId.INSTAMART: 10150,
    PlatformId.FLIPKART_MINUTES: 9850,
    PlatformId.BB_NOW: 9900,
    PlatformId.AMAZON_NOW: 9950,
    PlatformId.JIOMART: 9600,
    PlatformId.DMART_READY: 9400,
}
STOCKOUT_RATE = 0.05


@dataclass(frozen=True)
class MockProduct:
    product_id: str
    title: str
    pack_desc: str
    ean: str | None = None
    search_text: str = ""


def _h(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("|".join(parts).encode()).digest()[:8], "big")


class MockAdapter:
    adapter_id = "mock"
    capabilities = SourceCapabilities(search=True, item=True, coverage=False, fees=False)

    def __init__(
        self,
        products: Sequence[MockProduct],
        today: Callable[[], date] = lambda: datetime.now(UTC).date(),
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._products = {p.product_id: p for p in products}
        self._today = today
        self._now = now

    @staticmethod
    def platform_ref(platform_id: PlatformId, product_id: str) -> str:
        return f"mock-{platform_id.value}-{product_id}"

    def _item(self, platform_id: PlatformId, p: MockProduct, pincode: str) -> SourceItem:
        day = self._today().isoformat()
        base = 2000 + _h("base", p.product_id) % 48000  # Rs 20 - Rs 500, stable per product
        noise_bp = 9700 + _h("noise", platform_id.value, p.product_id, pincode, day) % 601
        price = base * PLATFORM_SKEW_BP[platform_id] * noise_bp // 100_000_000
        price = max(100, price - price % 100)  # whole rupees
        mrp = max(price, (base * 105 // 100) // 100 * 100)
        stock_roll = _h("stock", platform_id.value, p.product_id, pincode, day) % 10_000
        return SourceItem(
            platform_id=platform_id,
            platform_ref=self.platform_ref(platform_id, p.product_id),
            title=p.title,
            pack_desc=p.pack_desc,
            price_paise=price,
            mrp_paise=mrp,
            in_stock=stock_roll >= STOCKOUT_RATE * 10_000,
            ean=p.ean,
            observed_at=self._now(),
            confidence=0.9,
            source="mock",
            source_ref=f"mock:{day}",
        )

    async def search(
        self, platform_id: PlatformId, query: str, pincode: str, lat: float, lng: float
    ) -> list[SourceItem]:
        tokens = norm_query(query).split()
        hits = [
            p
            for p in self._products.values()
            if tokens and all(t in (p.search_text or p.title.lower()) for t in tokens)
        ]
        return [self._item(platform_id, p, pincode) for p in hits[:20]]

    async def get_item(
        self, platform_id: PlatformId, platform_ref: str, pincode: str, lat: float, lng: float
    ) -> SourceItem | None:
        prefix = f"mock-{platform_id.value}-"
        if not platform_ref.startswith(prefix):
            return None
        p = self._products.get(platform_ref.removeprefix(prefix))
        return self._item(platform_id, p, pincode) if p else None
