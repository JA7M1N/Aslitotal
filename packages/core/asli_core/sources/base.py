"""Adapter contracts. See docs/adr/0001-data-sources.md for the sourcing policy.

No adapter may log into a platform, use a user's platform credentials, bypass captchas or
bot protection, rotate proxies to avoid blocks, or call private platform APIs.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from asli_core.domain import PlatformId

Use = Literal["consumer", "b2b"]


class SourceCapabilities(BaseModel):
    search: bool
    item: bool
    coverage: bool
    fees: bool


class ComplianceFlags(BaseModel):
    adapter_id: str
    tos_reviewed: bool
    legal_opinion_ref: str | None
    max_rps: float = Field(gt=0)
    allowed_uses: set[Use]
    enabled: bool


class SourceItem(BaseModel):
    platform_id: PlatformId
    platform_ref: str
    title: str
    pack_desc: str | None
    price_paise: int = Field(ge=0)
    mrp_paise: int | None = Field(default=None, ge=0)
    in_stock: bool
    ean: str | None
    observed_at: datetime
    confidence: float = Field(ge=0, le=1)
    source: Literal["licensed", "mock", "public_page"] = "mock"
    source_ref: str | None = None


@runtime_checkable
class DataSourceAdapter(Protocol):
    adapter_id: str
    capabilities: SourceCapabilities

    async def search(
        self, platform_id: PlatformId, query: str, pincode: str, lat: float, lng: float
    ) -> list[SourceItem]: ...

    async def get_item(
        self, platform_id: PlatformId, platform_ref: str, pincode: str, lat: float, lng: float
    ) -> SourceItem | None: ...
