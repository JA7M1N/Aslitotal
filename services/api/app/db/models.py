"""SQLAlchemy 2 typed models for the AsliTotal core data model (see CLAUDE.md).

Conventions: money in integer paise (BigInteger), times as timestamptz (UTC),
entity ids are UUIDv7 stored as native uuid and exposed as str.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from asli_core.domain import (
    ConsentPurpose,
    CoverageStatus,
    FeeRuleStatus,
    MatchStatus,
    Membership,
    PlatformId,
    PriceSource,
    QuoteOptionKind,
    Unit,
    VerificationStatus,
    new_id,
)

EMBEDDING_DIM = 384


def pg_enum(enum_cls: type[StrEnum], name: str) -> SAEnum:
    """Postgres enum storing the StrEnum *values* (not member names)."""
    return SAEnum(
        enum_cls,
        name=name,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


PlatformEnum = pg_enum(PlatformId, "platform_id")
ConsentPurposeEnum = pg_enum(ConsentPurpose, "consent_purpose")
MembershipEnum = pg_enum(Membership, "membership")
CoverageStatusEnum = pg_enum(CoverageStatus, "coverage_status")
UnitEnum = pg_enum(Unit, "unit")
MatchStatusEnum = pg_enum(MatchStatus, "match_status")
PriceSourceEnum = pg_enum(PriceSource, "price_source")
FeeRuleStatusEnum = pg_enum(FeeRuleStatus, "fee_rule_status")
QuoteOptionKindEnum = pg_enum(QuoteOptionKind, "quote_option_kind")
VerificationStatusEnum = pg_enum(VerificationStatus, "verification_status")


def _id() -> Mapped[str]:
    return mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)


def _fk(target: str, *, nullable: bool = False, ondelete: str | None = None) -> Mapped[Any]:
    return mapped_column(
        Uuid(as_uuid=False), ForeignKey(target, ondelete=ondelete), nullable=nullable
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _platform_fk(*, primary_key: bool = False) -> Mapped[PlatformId]:
    return mapped_column(
        PlatformEnum, ForeignKey("platforms.id"), primary_key=primary_key, nullable=False
    )


def _pincode_col(*, primary_key: bool = False, fk: bool = True) -> Mapped[str]:
    args: list[Any] = [String(6)]
    if fk:
        args.append(ForeignKey("pincodes.pincode"))
    return mapped_column(*args, primary_key=primary_key, nullable=False)


# --- Users, consent, households -------------------------------------------------------


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = _id()
    auth_provider: Mapped[str] = mapped_column(String(32), nullable=False)  # google|anonymous
    auth_sub: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = _created_at()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        Index("uq_users_auth", "auth_provider", "auth_sub", unique=True),
        Index("ix_users_deleted_at", "deleted_at"),
    )


class Consent(Base):
    __tablename__ = "consents"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    purpose: Mapped[ConsentPurpose] = mapped_column(ConsentPurposeEnum, nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    granted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    ts: Mapped[datetime] = _created_at()
    __table_args__ = (Index("ix_consents_user_purpose_ts", "user_id", "purpose", "ts"),)


class Household(Base):
    __tablename__ = "households"
    id: Mapped[str] = _id()
    owner_user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    plan: Mapped[str] = mapped_column(String(32), nullable=False, default="free")


class UserMembership(Base):
    __tablename__ = "user_memberships"
    user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    platform_id: Mapped[PlatformId] = _platform_fk(primary_key=True)
    membership: Mapped[Membership] = mapped_column(MembershipEnum, primary_key=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


# --- Location ---------------------------------------------------------------------------


class Pincode(Base):
    __tablename__ = "pincodes"
    pincode: Mapped[str] = mapped_column(String(6), primary_key=True)
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str] = mapped_column(String(120), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    cluster_id: Mapped[str | None] = mapped_column(String(16), index=True)
    __table_args__ = (
        CheckConstraint("pincode ~ '^[1-9][0-9]{5}$'", name="pincode_format"),
        CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="latlng"),
        Index("ix_pincodes_lat_lng", "lat", "lng"),
    )


class Address(Base):
    __tablename__ = "addresses"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    pincode: Mapped[str] = _pincode_col()
    lat_r: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))  # rounded to 3 dp
    lng_r: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    label: Mapped[str | None] = mapped_column(String(60))


# --- Platforms and catalogue -------------------------------------------------------------


class Platform(Base):
    __tablename__ = "platforms"
    id: Mapped[PlatformId] = mapped_column(PlatformEnum, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    deep_link_template: Mapped[str | None] = mapped_column(Text)
    web_url: Mapped[str] = mapped_column(Text, nullable=False)
    affiliate_network: Mapped[str | None] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PlatformCoverage(Base):
    __tablename__ = "platform_coverage"
    platform_id: Mapped[PlatformId] = _platform_fk(primary_key=True)
    pincode: Mapped[str] = _pincode_col(primary_key=True)
    status: Mapped[CoverageStatus] = mapped_column(CoverageStatusEnum, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    __table_args__ = (Index("ix_platform_coverage_pincode", "pincode"),)


class Product(Base):
    __tablename__ = "products"
    id: Mapped[str] = _id()
    brand: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    variant: Mapped[str | None] = mapped_column(String(120))
    net_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[Unit] = mapped_column(UnitEnum, nullable=False)
    pack_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    category: Mapped[str | None] = mapped_column(String(80))
    ean: Mapped[str | None] = mapped_column(String(14))
    is_golden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    norm_key: Mapped[str] = mapped_column(String(255), nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    # Normalised brand + name + variant + compact quantity tokens, trigram-indexed for search.
    search_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    __table_args__ = (
        CheckConstraint("net_qty > 0", name="net_qty_positive"),
        CheckConstraint("pack_count >= 1", name="pack_count_positive"),
        Index("ix_products_norm_key", "norm_key"),
        Index("ix_products_ean", "ean"),
        Index(
            "uq_products_golden_norm_key",
            "norm_key",
            unique=True,
            postgresql_where=text("is_golden"),
        ),
        Index(
            "ix_products_search_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
        Index(
            "ix_products_embedding_ivfflat",
            "embedding",
            postgresql_using="ivfflat",
            postgresql_with={"lists": 100},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class PlatformListing(Base):
    __tablename__ = "platform_listings"
    id: Mapped[str] = _id()
    platform_id: Mapped[PlatformId] = _platform_fk()
    product_id: Mapped[str | None] = _fk("products.id", nullable=True, ondelete="SET NULL")
    platform_title: Mapped[str] = mapped_column(Text, nullable=False)
    platform_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    pack_desc: Mapped[str | None] = mapped_column(String(120))
    match_status: Mapped[MatchStatus] = mapped_column(
        MatchStatusEnum, nullable=False, default=MatchStatus.NONE
    )
    match_score: Mapped[float | None] = mapped_column(Float)
    __table_args__ = (
        Index("uq_platform_listings_ref", "platform_id", "platform_ref", unique=True),
        Index("ix_platform_listings_product", "product_id"),
        Index("ix_platform_listings_match_status", "match_status"),
    )


class PriceObservation(Base):
    __tablename__ = "price_observations"
    id: Mapped[str] = _id()
    listing_id: Mapped[str] = _fk("platform_listings.id", ondelete="CASCADE")
    pincode: Mapped[str] = _pincode_col()
    price_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mrp_paise: Mapped[int | None] = mapped_column(BigInteger)
    in_stock: Mapped[bool] = mapped_column(Boolean, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[PriceSource] = mapped_column(PriceSourceEnum, nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(255))
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    contributor_user_id: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    adapter_id: Mapped[str | None] = mapped_column(String(64))  # set for adapter-sourced rows
    __table_args__ = (
        CheckConstraint("price_paise >= 0", name="price_nonneg"),
        CheckConstraint("mrp_paise IS NULL OR mrp_paise >= 0", name="mrp_nonneg"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
    )


Index(
    "ix_price_obs_listing_pincode_observed",
    PriceObservation.listing_id,
    PriceObservation.pincode,
    PriceObservation.observed_at.desc(),
)


# --- Fees -------------------------------------------------------------------------------


class FeeRuleSet(Base):
    __tablename__ = "fee_rule_sets"
    id: Mapped[str] = _id()
    platform_id: Mapped[PlatformId] = _platform_fk()
    version: Mapped[str] = mapped_column(String(32), nullable=False)  # YYYY-MM-DD.N
    scope_city: Mapped[str] = mapped_column(String(120), nullable=False, default="*")
    scope_pincodes: Mapped[list[str]] = mapped_column(
        ARRAY(String(6)), nullable=False, server_default="{}"
    )
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    status: Mapped[FeeRuleStatus] = mapped_column(
        FeeRuleStatusEnum, nullable=False, default=FeeRuleStatus.DRAFT
    )
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    author: Mapped[str] = mapped_column(String(120), nullable=False)
    source_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (
        Index("uq_fee_rule_sets_platform_version", "platform_id", "version", unique=True),
        Index("ix_fee_rule_sets_platform_status_from", "platform_id", "status", "effective_from"),
        # Exactly one active set per (platform, scope). Published versions are immutable
        # (trigger trg_fee_rule_sets_immutable, migration 0004).
        Index(
            "uq_fee_rule_sets_one_active_per_scope",
            "platform_id",
            "scope_city",
            "scope_pincodes",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="effective_window"
        ),
    )


class FeeDriftAlert(Base):
    __tablename__ = "fee_drift_alerts"
    id: Mapped[str] = _id()
    platform_id: Mapped[PlatformId] = _platform_fk()
    city: Mapped[str] = mapped_column(String(120), nullable=False)
    fee_type: Mapped[str] = mapped_column(String(32), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    outside_count: Mapped[int] = mapped_column(Integer, nullable=False)
    example_ids: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), nullable=False, server_default="{}"
    )
    rule_set_version: Mapped[str | None] = mapped_column(String(32))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (
        Index(
            "ix_fee_drift_alerts_open",
            "platform_id",
            "city",
            "fee_type",
            postgresql_where=text("resolved_at IS NULL"),
        ),
    )


class FeeObservation(Base):
    __tablename__ = "fee_observations"
    id: Mapped[str] = _id()
    platform_id: Mapped[PlatformId] = _platform_fk()
    pincode: Mapped[str] = _pincode_col()
    fee_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cart_subtotal_paise: Mapped[int | None] = mapped_column(BigInteger)
    observed_local_time: Mapped[str | None] = mapped_column(String(5))  # HH:MM IST
    condition_tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)), nullable=False, server_default="{}"
    )
    verification_id: Mapped[str | None] = _fk(
        "verifications.id", nullable=True, ondelete="SET NULL"
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        Index("ix_fee_obs_platform_pincode_observed", "platform_id", "pincode", "observed_at"),
    )


# --- Carts and quotes -------------------------------------------------------------------


class Cart(Base):
    __tablename__ = "carts"
    id: Mapped[str] = _id()
    user_id: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="CASCADE")
    pincode: Mapped[str] = _pincode_col()
    name: Mapped[str | None] = mapped_column(String(120))
    is_regular: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = _created_at()


class CartItem(Base):
    __tablename__ = "cart_items"
    cart_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("carts.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("products.id"), primary_key=True
    )
    qty: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (CheckConstraint("qty > 0", name="qty_positive"),)


class Quote(Base):
    __tablename__ = "quotes"
    id: Mapped[str] = _id()
    cart_id: Mapped[str | None] = _fk("carts.id", nullable=True, ondelete="SET NULL")
    user_id: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    pincode: Mapped[str] = _pincode_col()
    context: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (
        Index("ix_quotes_user_created", "user_id", "created_at"),
        Index("ix_quotes_created_at", "created_at"),
    )


class QuoteOption(Base):
    __tablename__ = "quote_options"
    id: Mapped[str] = _id()
    quote_id: Mapped[str] = _fk("quotes.id", ondelete="CASCADE")
    kind: Mapped[QuoteOptionKind] = mapped_column(QuoteOptionKindEnum, nullable=False)
    platforms: Mapped[list[str]] = mapped_column(ARRAY(String(32)), nullable=False)
    subtotal_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fees: Mapped[Any] = mapped_column(JSONB, nullable=False, default=list)
    total_min: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_expected: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_max: Mapped[int] = mapped_column(BigInteger, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    missing: Mapped[Any] = mapped_column(JSONB, nullable=False, default=list)
    rule_set_ids: Mapped[list[str]] = mapped_column(
        ARRAY(Uuid(as_uuid=False)), nullable=False, server_default="{}"
    )
    rank: Mapped[int | None] = mapped_column(Integer)  # None = excluded (see excluded_reason)
    excluded_reason: Mapped[str | None] = mapped_column(String(40))
    # Full option as returned by /v1/compare (fee lines, nudges, explanation, ...).
    detail: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    __table_args__ = (
        CheckConstraint(
            "total_min <= total_expected AND total_expected <= total_max", name="total_order"
        ),
        CheckConstraint(
            "(rank IS NULL) = (excluded_reason IS NOT NULL)", name="ranked_or_excluded"
        ),
        Index("ix_quote_options_quote", "quote_id", "rank"),
    )


# --- Verification and accuracy ----------------------------------------------------------


class Verification(Base):
    __tablename__ = "verifications"
    id: Mapped[str] = _id()
    user_id: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    quote_id: Mapped[str | None] = _fk("quotes.id", nullable=True, ondelete="SET NULL")
    platform_id: Mapped[PlatformId | None] = mapped_column(PlatformEnum, ForeignKey("platforms.id"))
    parsed: Mapped[Any | None] = mapped_column(JSONB)
    actual_total_paise: Mapped[int | None] = mapped_column(BigInteger)
    error_paise: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[VerificationStatus] = mapped_column(
        VerificationStatusEnum, nullable=False, default=VerificationStatus.PENDING
    )
    image_key: Mapped[str | None] = mapped_column(String(255))
    image_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    # Ingestion (Prompt 6)
    pincode: Mapped[str | None] = mapped_column(String(6), ForeignKey("pincodes.pincode"))
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # none_as_null: clearing writes SQL NULL (not JSON null) so retention queries see it.
    raw_blocks: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    parse_confidence: Mapped[float | None] = mapped_column(Float)
    needs_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Accuracy loop (Prompt 14): link to the quote option it checks, or "unlinked".
    quote_option_id: Mapped[str | None] = _fk(
        "quote_options.id", nullable=True, ondelete="SET NULL"
    )
    quote_link: Mapped[str | None] = mapped_column(String(16))  # linked | unlinked
    item_overlap: Mapped[float | None] = mapped_column(Float)
    __table_args__ = (
        Index("ix_verifications_user_created", "user_id", "created_at"),
        Index(
            "ix_verifications_matched",
            "created_at",
            postgresql_where=text("status = 'matched' AND error_paise IS NOT NULL"),
        ),
        Index("ix_verifications_needs_review", "created_at", postgresql_where=text("needs_review")),
        Index(
            "ix_verifications_retention",
            "created_at",
            postgresql_where=text("image_key IS NOT NULL OR raw_blocks IS NOT NULL"),
        ),
    )


class AccuracyStat(Base):
    __tablename__ = "accuracy_stats"
    platform_id: Mapped[PlatformId] = _platform_fk(primary_key=True)
    pincode_cluster: Mapped[str] = mapped_column(String(16), primary_key=True)
    time_band: Mapped[str] = mapped_column(String(8), primary_key=True)  # day|peak|late
    window_days: Mapped[int] = mapped_column(Integer, primary_key=True)
    n: Mapped[int] = mapped_column(Integer, nullable=False)
    pct_within_1000: Mapped[float] = mapped_column(Float, nullable=False)
    mae_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    bias_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Contributor(Base):
    """Reputation (0..1) of a user's contributed facts; scales their price confidence."""

    __tablename__ = "contributors"
    user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.5, server_default="0.5")
    contributions: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    agreements: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    outliers: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    updated_at: Mapped[datetime] = _created_at()


class AdminAlert(Base):
    """Operational alerts for the admin console (e.g. systematic quote bias)."""

    __tablename__ = "admin_alerts"
    id: Mapped[str] = _id()
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    platform_id: Mapped[PlatformId | None] = mapped_column(PlatformEnum, ForeignKey("platforms.id"))
    scope: Mapped[str] = mapped_column(String(80), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (
        Index(
            "uq_admin_alerts_open",
            "kind",
            "platform_id",
            "scope",
            unique=True,
            postgresql_where=text("resolved_at IS NULL"),
        ),
    )


class SavingsLedger(Base):
    __tablename__ = "savings_ledger"
    id: Mapped[str] = _id()
    household_id: Mapped[str | None] = _fk("households.id", nullable=True, ondelete="SET NULL")
    user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    month: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM
    fees_paid_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    avoidable_fees_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    savings_paise: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    __table_args__ = (Index("uq_savings_ledger_user_month", "user_id", "month", unique=True),)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    product_id: Mapped[str] = _fk("products.id", ondelete="CASCADE")
    pincode: Mapped[str] = _pincode_col()
    target_unit_price_paise: Mapped[int | None] = mapped_column(BigInteger)
    target_price_paise: Mapped[int | None] = mapped_column(BigInteger)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Throttle state (Prompt 15): push when the condition becomes true, max once per 24 h.
    condition_met: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    last_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (
        CheckConstraint(
            "target_unit_price_paise IS NOT NULL OR target_price_paise IS NOT NULL",
            name="has_target",
        ),
        Index("ix_alerts_active", "product_id", "pincode", postgresql_where=text("active")),
    )


class PushToken(Base):
    __tablename__ = "push_tokens"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    token: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)  # android | ios
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (Index("ix_push_tokens_user", "user_id"),)


class NotificationLog(Base):
    """One row per push sent; (user, kind, ref) unique keeps scheduled pushes idempotent."""

    __tablename__ = "notification_log"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    kind: Mapped[str] = mapped_column(String(32), nullable=False)  # price_alert | monthly_report
    ref: Mapped[str] = mapped_column(String(64), nullable=False)
    sent_at: Mapped[datetime] = _created_at()
    __table_args__ = (Index("uq_notification_log", "user_id", "kind", "ref", unique=True),)


class HouseholdMember(Base):
    __tablename__ = "household_members"
    household_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("households.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="member")
    joined_at: Mapped[datetime] = _created_at()
    __table_args__ = (Index("uq_household_members_user", "user_id", unique=True),)


class HouseholdInvite(Base):
    __tablename__ = "household_invites"
    id: Mapped[str] = _id()
    household_id: Mapped[str] = _fk("households.id", ondelete="CASCADE")
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_by: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_by: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()


class SavingsEntry(Base):
    """Per-checkout facts behind savings_ledger (which is re-summed from these)."""

    __tablename__ = "savings_entries"
    verification_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("verifications.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    platform_id: Mapped[PlatformId] = _platform_fk()
    fees_paid_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    avoidable_fees_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    savings_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fee_types: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict)
    baseline_platform: Mapped[str | None] = mapped_column(String(32))
    baseline_expected_paise: Mapped[int | None] = mapped_column(BigInteger)
    actual_total_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (Index("ix_savings_entries_user_month", "user_id", "month"),)


# --- Monetisation -----------------------------------------------------------------------


class AffiliateClick(Base):
    __tablename__ = "affiliate_clicks"
    id: Mapped[str] = _id()
    user_id: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="SET NULL")
    quote_option_id: Mapped[str | None] = _fk(
        "quote_options.id", nullable=True, ondelete="SET NULL"
    )
    platform_id: Mapped[PlatformId] = _platform_fk()
    network: Mapped[str | None] = mapped_column(String(40))
    click_ref: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    ts: Mapped[datetime] = _created_at()
    __table_args__ = (Index("ix_affiliate_clicks_ts", "ts"),)


class AffiliateConversion(Base):
    __tablename__ = "affiliate_conversions"
    id: Mapped[str] = _id()
    network: Mapped[str] = mapped_column(String(40), nullable=False)
    click_ref: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    amount_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)  # our commission
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    ts: Mapped[datetime] = _created_at()
    transaction_id: Mapped[str] = mapped_column(String(120), nullable=False)
    order_amount_paise: Mapped[int | None] = mapped_column(BigInteger)
    platform_id: Mapped[PlatformId | None] = mapped_column(
        PlatformEnum, ForeignKey("platforms.id"), nullable=True
    )
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="postback")
    updated_at: Mapped[datetime] = _created_at()
    __table_args__ = (UniqueConstraint("network", "transaction_id"),)


class AffiliateProgram(Base):
    """Per-platform programme metadata, edited in the admin console (no terms in code)."""

    __tablename__ = "affiliate_programs"
    platform_id: Mapped[PlatformId] = _platform_fk(primary_key=True)
    network: Mapped[str] = mapped_column(String(40), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    payout_notes: Mapped[str | None] = mapped_column(Text)
    last_checked: Mapped[date | None] = mapped_column(Date)
    updated_by: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_at: Mapped[datetime] = _created_at()


class SponsoredPlacement(Base):
    __tablename__ = "sponsored_placements"
    id: Mapped[str] = _id()
    brand: Mapped[str] = mapped_column(String(120), nullable=False)
    product_id: Mapped[str] = _fk("products.id", ondelete="CASCADE")
    slot: Mapped[str] = mapped_column(String(40), nullable=False)
    label_text: Mapped[str] = mapped_column(String(60), nullable=False, default="Sponsored")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="window"),
        CheckConstraint("slot IN ('search_top', 'substitute_suggestion')", name="slot"),
    )


# --- B2B --------------------------------------------------------------------------------


class B2BOrg(Base):
    __tablename__ = "b2b_orgs"
    id: Mapped[str] = _id()
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    plan: Mapped[str] = mapped_column(String(32), nullable=False, default="pilot")


class B2BApiKey(Base):
    __tablename__ = "b2b_api_keys"
    id: Mapped[str] = _id()
    org_id: Mapped[str] = _fk("b2b_orgs.id", ondelete="CASCADE")
    key_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    key_prefix: Mapped[str] = mapped_column(String(12), nullable=False, default="")
    created_at: Mapped[datetime] = _created_at()
    scopes: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, server_default="{}"
    )
    rate_limit_per_min: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class B2BWatchlist(Base):
    __tablename__ = "b2b_watchlists"
    id: Mapped[str] = _id()
    org_id: Mapped[str] = _fk("b2b_orgs.id", ondelete="CASCADE")
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="Watchlist")
    product_ids: Mapped[list[str]] = mapped_column(
        ARRAY(Uuid(as_uuid=False)), nullable=False, server_default="{}"
    )
    pincodes: Mapped[list[str]] = mapped_column(
        ARRAY(String(6)), nullable=False, server_default="{}"
    )


class B2BDaily(Base):
    """One aggregated cell: product x platform x pincode cluster x IST day (no personal data)."""

    __tablename__ = "b2b_daily"
    product_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    platform_id: Mapped[PlatformId] = mapped_column(PlatformEnum, primary_key=True)
    cluster_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    suppressed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    licensed_only: Mapped[bool] = mapped_column(Boolean, nullable=False)
    obs_count: Mapped[int] = mapped_column(Integer, nullable=False)
    distinct_contributors: Mapped[int] = mapped_column(Integer, nullable=False)
    median_price_paise: Mapped[int | None] = mapped_column(BigInteger)
    min_price_paise: Mapped[int | None] = mapped_column(BigInteger)
    in_stock_rate: Mapped[float | None] = mapped_column(Float)
    low_30d_paise: Mapped[int | None] = mapped_column(BigInteger)
    median_mrp_paise: Mapped[int | None] = mapped_column(BigInteger)
    discount_vs_mrp_pct: Mapped[float | None] = mapped_column(Float)
    fee_load_500_paise: Mapped[int | None] = mapped_column(BigInteger)
    fee_load_500_verified_paise: Mapped[int | None] = mapped_column(BigInteger)
    computed_at: Mapped[datetime] = _created_at()


class FeeIndexMonthly(Base):
    __tablename__ = "fee_index_monthly"
    platform_id: Mapped[PlatformId] = mapped_column(PlatformEnum, primary_key=True)
    city: Mapped[str] = mapped_column(String(80), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # YYYY-MM (IST)
    orders: Mapped[int] = mapped_column(Integer, nullable=False)
    avg_fees_paise: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fee_type_share: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False)
    avg_fee_by_type_paise: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False)
    computed_at: Mapped[datetime] = _created_at()


class B2BUsage(Base):
    __tablename__ = "b2b_usage"
    id: Mapped[str] = _id()
    org_id: Mapped[str] = _fk("b2b_orgs.id", ondelete="CASCADE")
    api_key_id: Mapped[str] = _fk("b2b_api_keys.id", ondelete="CASCADE")
    endpoint: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[int] = mapped_column(Integer, nullable=False)
    rows_returned: Mapped[int] = mapped_column(Integer, nullable=False)
    ts: Mapped[datetime] = _created_at()
    __table_args__ = (Index("ix_b2b_usage_org_ts", "org_id", "ts"),)


class FeatureFlag(Base):
    __tablename__ = "feature_flags"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class WaitlistEntry(Base):
    __tablename__ = "waitlist"
    id: Mapped[str] = _id()
    user_id: Mapped[str | None] = _fk("users.id", nullable=True, ondelete="CASCADE")
    pincode: Mapped[str] = mapped_column(String(6), nullable=False)
    city: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (
        CheckConstraint("pincode ~ '^[1-9][0-9]{5}$'", name="pincode_format"),
        UniqueConstraint("user_id", "pincode"),
        Index("ix_waitlist_city", "city"),
    )


class DataExport(Base):
    __tablename__ = "data_exports"
    id: Mapped[str] = _id()
    user_id: Mapped[str] = _fk("users.id", ondelete="CASCADE")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    object_key: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="status"),
        Index("ix_data_exports_user_created", "user_id", "created_at"),
    )


class B2BExport(Base):
    __tablename__ = "b2b_exports"
    id: Mapped[str] = _id()
    org_id: Mapped[str] = _fk("b2b_orgs.id", ondelete="CASCADE")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    object_key: Mapped[str | None] = mapped_column(String(255))
    row_count: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'done', 'failed')", name="status"),
    )


# --- Governance -------------------------------------------------------------------------


class DataSourceFlags(Base):
    __tablename__ = "data_source_flags"
    adapter_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tos_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    legal_opinion_ref: Mapped[str | None] = mapped_column(Text)
    max_rps: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    allowed_uses: Mapped[list[str]] = mapped_column(
        ARRAY(String(16)), nullable=False, server_default="{}"
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_by: Mapped[str] = mapped_column(String(120), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    __table_args__ = (
        CheckConstraint("max_rps > 0", name="max_rps_positive"),
        CheckConstraint("allowed_uses <@ ARRAY['consumer','b2b']::varchar[]", name="allowed_uses"),
    )


class AdminUser(Base):
    """Admin console users (Prompt 16). Password is scrypt-hashed; TOTP is required."""

    __tablename__ = "admin_users"
    id: Mapped[str] = _id()
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    totp_secret: Mapped[str] = mapped_column(String(64), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="editor")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created_at()
    __table_args__ = (
        Index("uq_admin_users_email", text("lower(email)"), unique=True),
        CheckConstraint("role IN ('admin', 'editor')", name="role_valid"),
    )


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[str] = _id()
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    diff: Mapped[Any | None] = mapped_column(JSONB)
    ts: Mapped[datetime] = _created_at()
    __table_args__ = (Index("ix_audit_log_entity", "entity", "entity_id", "ts"),)
