"""Fixed vocabularies used by the data model."""

from enum import StrEnum


class ConsentPurpose(StrEnum):
    CONTRIBUTE_PRICES = "contribute_prices"
    B2B_AGGREGATE = "b2b_aggregate"
    ANALYTICS = "analytics"
    MARKETING = "marketing"


class Membership(StrEnum):
    ZEPTO_CLUB = "zepto_club"
    SWIGGY_ONE = "swiggy_one"
    AMAZON_PRIME = "amazon_prime"
    OTHER = "other"


class CoverageStatus(StrEnum):
    SERVICEABLE = "serviceable"
    UNSERVICEABLE = "unserviceable"
    UNKNOWN = "unknown"


class Unit(StrEnum):
    G = "g"
    ML = "ml"
    PCS = "pcs"


class MatchStatus(StrEnum):
    AUTO = "auto"
    REVIEW = "review"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    NONE = "none"


class PriceSource(StrEnum):
    CONTRIBUTED = "contributed"
    LICENSED = "licensed"
    MOCK = "mock"
    PUBLIC_PAGE = "public_page"


class FeeRuleStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    RETIRED = "retired"


class QuoteOptionKind(StrEnum):
    SINGLE = "single"
    SPLIT = "split"


class VerificationStatus(StrEnum):
    PENDING = "pending"
    PARSED = "parsed"
    MATCHED = "matched"
    REJECTED = "rejected"
