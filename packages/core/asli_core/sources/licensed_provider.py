"""Generic HTTP adapter for a commercial quick-commerce data provider.

Everything provider-specific lives in a mapping YAML (see provider_mapping.example.yaml):
endpoint paths and parameter names, provider platform names -> our PlatformId, and response
field paths -> SourceItem. We send ONLY the API key the provider issued to us: no platform
credentials, no proxy rotation, no captcha handling.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Literal

import httpx
import yaml
from pydantic import BaseModel

from asli_core.domain import PlatformId
from asli_core.sources.base import SourceCapabilities, SourceItem


class EndpointSpec(BaseModel):
    path: str
    params: dict[str, str]  # our name (query/ref/platform/lat/lon/pincode) -> provider param


class FieldMap(BaseModel):
    platform_ref: str
    title: str
    price: str
    in_stock: str
    pack_desc: str | None = None
    mrp: str | None = None
    ean: str | None = None


class ProviderMapping(BaseModel):
    platforms: dict[str, PlatformId]  # provider platform name -> our id
    search: EndpointSpec
    item: EndpointSpec
    auth_header: str = "X-API-Key"
    items_path: str
    item_path: str
    request_id_header: str | None = None
    request_id_path: str | None = None
    price_unit: Literal["rupees", "paise"] = "rupees"
    confidence: float = 0.85
    fields: FieldMap

    @classmethod
    def load(cls, path: str | Path) -> ProviderMapping:
        with open(path, encoding="utf-8") as fh:
            return cls.model_validate(yaml.safe_load(fh))

    def provider_platform(self, platform_id: PlatformId) -> str:
        for name, pid in self.platforms.items():
            if pid is platform_id:
                return name
        raise KeyError(f"provider mapping has no platform for {platform_id.value}")


def dig(obj: Any, path: str | None) -> Any:
    """Follow a dotted path ("data.items", "price.value") through dicts; None if missing."""
    if path is None:
        return None
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


class LicensedProviderAdapter:
    adapter_id = "licensed_provider"
    capabilities = SourceCapabilities(search=True, item=True, coverage=False, fees=False)

    def __init__(
        self,
        base_url: str,
        api_key: str,
        mapping: ProviderMapping,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_s: float = 8.0,
    ) -> None:
        if not base_url or not api_key:
            raise ValueError("PROVIDER_BASE_URL and PROVIDER_API_KEY are required")
        self.mapping = mapping
        self._client = client or httpx.AsyncClient(timeout=timeout_s)
        self._base_url = base_url.rstrip("/")
        self._headers = {mapping.auth_header: api_key}

    async def aclose(self) -> None:
        await self._client.aclose()

    def _params(self, spec: EndpointSpec, values: dict[str, str]) -> dict[str, str]:
        return {spec.params[k]: v for k, v in values.items() if k in spec.params}

    async def _get(self, spec: EndpointSpec, values: dict[str, str]) -> tuple[Any, str | None]:
        resp = await self._client.get(
            f"{self._base_url}{spec.path}",
            params=self._params(spec, values),
            headers=self._headers,
        )
        resp.raise_for_status()
        body = resp.json()
        req_id = None
        if self.mapping.request_id_header:
            req_id = resp.headers.get(self.mapping.request_id_header)
        req_id = req_id or dig(body, self.mapping.request_id_path)
        return body, (str(req_id) if req_id is not None else None)

    def _paise(self, raw: Any) -> int | None:
        if raw is None or raw == "":
            return None
        value = Decimal(str(raw))
        if self.mapping.price_unit == "rupees":
            value *= 100
        return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))

    def _to_item(
        self, platform_id: PlatformId, raw: dict[str, Any], req_id: str | None
    ) -> SourceItem | None:
        f = self.mapping.fields
        price = self._paise(dig(raw, f.price))
        ref = dig(raw, f.platform_ref)
        title = dig(raw, f.title)
        if price is None or ref is None or not title:
            return None  # incomplete record: skip rather than guess
        ean = dig(raw, f.ean)
        pack = dig(raw, f.pack_desc)
        return SourceItem(
            platform_id=platform_id,
            platform_ref=str(ref),
            title=str(title),
            pack_desc=str(pack) if pack is not None else None,
            price_paise=price,
            mrp_paise=self._paise(dig(raw, f.mrp)),
            in_stock=bool(dig(raw, f.in_stock)),
            ean=str(ean) if ean else None,
            observed_at=datetime.now(UTC),
            confidence=self.mapping.confidence,
            source="licensed",
            source_ref=req_id,
        )

    def _location(self, pincode: str, lat: float, lng: float) -> dict[str, str]:
        return {"pincode": pincode, "lat": f"{lat:.4f}", "lon": f"{lng:.4f}"}

    async def search(
        self, platform_id: PlatformId, query: str, pincode: str, lat: float, lng: float
    ) -> list[SourceItem]:
        values = {
            "query": query,
            "platform": self.mapping.provider_platform(platform_id),
            **self._location(pincode, lat, lng),
        }
        body, req_id = await self._get(self.mapping.search, values)
        raw_items = dig(body, self.mapping.items_path) or []
        items = [self._to_item(platform_id, r, req_id) for r in raw_items if isinstance(r, dict)]
        return [i for i in items if i is not None]

    async def get_item(
        self, platform_id: PlatformId, platform_ref: str, pincode: str, lat: float, lng: float
    ) -> SourceItem | None:
        values = {
            "ref": platform_ref,
            "platform": self.mapping.provider_platform(platform_id),
            **self._location(pincode, lat, lng),
        }
        try:
            body, req_id = await self._get(self.mapping.item, values)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                return None
            raise
        raw = dig(body, self.mapping.item_path)
        return self._to_item(platform_id, raw, req_id) if isinstance(raw, dict) else None
