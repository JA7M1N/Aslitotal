"""Domain primitives shared across services."""

from asli_core.domain.enums import (
    ConsentPurpose,
    CoverageStatus,
    FeeRuleStatus,
    MatchStatus,
    Membership,
    PriceSource,
    QuoteOptionKind,
    Unit,
    VerificationStatus,
)
from asli_core.domain.ids import new_id, uuid7
from asli_core.domain.platforms import PLATFORM_IDS, PlatformId, is_platform_id

__all__ = [
    "PLATFORM_IDS",
    "ConsentPurpose",
    "CoverageStatus",
    "FeeRuleStatus",
    "MatchStatus",
    "Membership",
    "PlatformId",
    "PriceSource",
    "QuoteOptionKind",
    "Unit",
    "VerificationStatus",
    "is_platform_id",
    "new_id",
    "uuid7",
]
