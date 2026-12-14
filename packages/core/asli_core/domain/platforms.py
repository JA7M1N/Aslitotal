"""Fixed platform id enum (see CLAUDE.md)."""

from enum import StrEnum
from typing import Final


class PlatformId(StrEnum):
    BLINKIT = "blinkit"
    ZEPTO = "zepto"
    INSTAMART = "instamart"
    FLIPKART_MINUTES = "flipkart_minutes"
    BB_NOW = "bb_now"
    AMAZON_NOW = "amazon_now"
    JIOMART = "jiomart"
    DMART_READY = "dmart_ready"


PLATFORM_IDS: Final[tuple[str, ...]] = tuple(p.value for p in PlatformId)


def is_platform_id(value: str) -> bool:
    return value in PLATFORM_IDS
