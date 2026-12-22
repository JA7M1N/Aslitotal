"""B2B data product: eligibility view, daily cells, fee index, usage metering, exports

Revision ID: 0010_b2b
Revises: 0009_affiliate
Create Date: 2026-12-23 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_b2b"
down_revision: str | None = "0009_affiliate"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLATFORM = postgresql.ENUM(name="platform_id", create_type=False)

# The one definition of "B2B-eligible". Every B2B aggregate reads from this view.
#  (a) contributed rows whose contributor's latest b2b_aggregate consent is a grant;
#  (b) licensed rows whose adapter's flags allow "b2b";
#  (c) mock rows only when the session sets asli.b2b_include_mock = 'on' (never in production).
ELIGIBLE_VIEW = """
CREATE VIEW b2b_eligible_observations AS
SELECT po.id, pl.product_id, pl.platform_id, po.pincode, pc.cluster_id, pc.city,
       po.price_paise, po.mrp_paise, po.in_stock, po.observed_at, po.source,
       po.contributor_user_id
FROM price_observations po
JOIN platform_listings pl ON pl.id = po.listing_id
JOIN pincodes pc ON pc.pincode = po.pincode
WHERE pl.product_id IS NOT NULL
  AND pl.match_status IN ('auto', 'confirmed')
  AND (
    (po.source = 'contributed' AND po.contributor_user_id IS NOT NULL AND (
      SELECT c.granted FROM consents c
      WHERE c.user_id = po.contributor_user_id AND c.purpose = 'b2b_aggregate'
      ORDER BY c.ts DESC, c.id DESC LIMIT 1
    ) IS TRUE)
    OR (po.source = 'licensed' AND EXISTS (
      SELECT 1 FROM data_source_flags f
      WHERE f.adapter_id = coalesce(po.adapter_id, 'licensed_provider')
        AND 'b2b' = ANY (f.allowed_uses)
    ))
    OR (po.source = 'mock' AND current_setting('asli.b2b_include_mock', true) = 'on')
  )
"""


def upgrade() -> None:
    op.add_column("price_observations", sa.Column("adapter_id", sa.String(64)))
    op.execute(ELIGIBLE_VIEW)
    op.create_table(
        "b2b_daily",
        sa.Column("product_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("platform_id", PLATFORM, nullable=False),
        sa.Column("cluster_id", sa.String(16), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("suppressed", sa.Boolean(), nullable=False),
        sa.Column("licensed_only", sa.Boolean(), nullable=False),
        sa.Column("obs_count", sa.Integer(), nullable=False),
        sa.Column("distinct_contributors", sa.Integer(), nullable=False),
        sa.Column("median_price_paise", sa.BigInteger()),
        sa.Column("min_price_paise", sa.BigInteger()),
        sa.Column("in_stock_rate", sa.Float()),
        sa.Column("low_30d_paise", sa.BigInteger()),
        sa.Column("median_mrp_paise", sa.BigInteger()),
        sa.Column("discount_vs_mrp_pct", sa.Float()),
        sa.Column("fee_load_500_paise", sa.BigInteger()),
        sa.Column("fee_load_500_verified_paise", sa.BigInteger()),
        sa.Column(
            "computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint(
            "product_id", "platform_id", "cluster_id", "day", name=op.f("pk_b2b_daily")
        ),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["products.id"],
            name=op.f("fk_b2b_daily_product_id_products"),
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_b2b_daily_day", "b2b_daily", ["day"])
    op.create_table(
        "fee_index_monthly",
        sa.Column("platform_id", PLATFORM, nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("orders", sa.Integer(), nullable=False),
        sa.Column("avg_fees_paise", sa.BigInteger(), nullable=False),
        sa.Column("fee_type_share", postgresql.JSONB(), nullable=False),
        sa.Column("avg_fee_by_type_paise", postgresql.JSONB(), nullable=False),
        sa.Column(
            "computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("platform_id", "city", "month", name=op.f("pk_fee_index_monthly")),
    )
    op.create_table(
        "b2b_usage",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("org_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("api_key_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("endpoint", sa.String(80), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("rows_returned", sa.Integer(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["b2b_orgs.id"],
            name=op.f("fk_b2b_usage_org_id_b2b_orgs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["api_key_id"],
            ["b2b_api_keys.id"],
            name=op.f("fk_b2b_usage_api_key_id_b2b_api_keys"),
            ondelete="CASCADE",
        ),
    )
    op.create_index("ix_b2b_usage_org_ts", "b2b_usage", ["org_id", "ts"])
    op.create_table(
        "b2b_exports",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("org_id", sa.Uuid(as_uuid=False), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("params", postgresql.JSONB(), nullable=False),
        sa.Column("object_key", sa.String(255)),
        sa.Column("row_count", sa.Integer()),
        sa.Column("error", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["b2b_orgs.id"],
            name=op.f("fk_b2b_exports_org_id_b2b_orgs"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'done', 'failed')", name=op.f("ck_b2b_exports_status")
        ),
    )
    op.add_column(
        "b2b_watchlists",
        sa.Column("name", sa.String(120), nullable=False, server_default="Watchlist"),
    )
    op.add_column(
        "b2b_api_keys", sa.Column("key_prefix", sa.String(12), nullable=False, server_default="")
    )
    op.add_column(
        "b2b_api_keys",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_column("b2b_api_keys", "created_at")
    op.drop_column("b2b_api_keys", "key_prefix")
    op.drop_column("b2b_watchlists", "name")
    op.drop_table("b2b_exports")
    op.drop_index("ix_b2b_usage_org_ts", table_name="b2b_usage")
    op.drop_table("b2b_usage")
    op.drop_table("fee_index_monthly")
    op.drop_index("ix_b2b_daily_day", table_name="b2b_daily")
    op.drop_table("b2b_daily")
    op.execute("DROP VIEW IF EXISTS b2b_eligible_observations")
    op.drop_column("price_observations", "adapter_id")
