"""Matching inputs and outputs."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from asli_core.domain.enums import Unit

MatchStatusLit = Literal["auto", "review", "none"]


@dataclass(frozen=True)
class ProductRef:
    id: str
    brand: str
    name: str
    variant: str | None
    net_qty: Decimal
    unit: Unit
    pack_count: int = 1
    ean: str | None = None
    norm_key: str | None = None
    category: str | None = None


@dataclass(frozen=True)
class ListingIn:
    title: str
    platform_id: str | None = None
    pack_desc: str | None = None
    ean: str | None = None


@dataclass
class MatchResult:
    product_id: str | None
    status: MatchStatusLit
    score: float
    reasons: list[str] = field(default_factory=list)
