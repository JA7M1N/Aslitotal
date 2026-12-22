"""affiliate programmes, conversion dedupe, sponsored slot check

Revision ID: 0009_affiliate
Revises: 0008_admin
Create Date: 2026-12-23 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_affiliate"
down_revision: str | None = "0008_admin"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLATFORM = postgresql.ENUM(name="platform_id", create_type=False)


def upgrade() -> None:
    op.create_table(
        "affiliate_programs",
        sa.Column("platform_id", PLATFORM, nullable=False),
        sa.Column("network", sa.String(40), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("payout_notes", sa.Text()),
        sa.Column("last_checked", sa.Date()),
        sa.Column("updated_by", sa.String(120), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("platform_id", name=op.f("pk_affiliate_programs")),
        sa.ForeignKeyConstraint(
            ["platform_id"],
            ["platforms.id"],
            name=op.f("fk_affiliate_programs_platform_id_platforms"),
        ),
    )
    op.add_column("affiliate_conversions", sa.Column("transaction_id", sa.String(120)))
    op.execute("UPDATE affiliate_conversions SET transaction_id = id::text")
    op.alter_column("affiliate_conversions", "transaction_id", nullable=False)
    op.add_column("affiliate_conversions", sa.Column("order_amount_paise", sa.BigInteger()))
    op.add_column(
        "affiliate_conversions",
        sa.Column(
            "platform_id",
            PLATFORM,
            sa.ForeignKey(
                "platforms.id", name=op.f("fk_affiliate_conversions_platform_id_platforms")
            ),
        ),
    )
    op.add_column(
        "affiliate_conversions",
        sa.Column("source", sa.String(16), nullable=False, server_default="postback"),
    )
    op.add_column(
        "affiliate_conversions",
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_unique_constraint(
        op.f("uq_affiliate_conversions_network_transaction_id"),
        "affiliate_conversions",
        ["network", "transaction_id"],
    )
    op.create_check_constraint(
        op.f("ck_sponsored_placements_slot"),
        "sponsored_placements",
        "slot IN ('search_top', 'substitute_suggestion')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_sponsored_placements_slot"), "sponsored_placements", type_="check")
    op.drop_constraint(
        op.f("uq_affiliate_conversions_network_transaction_id"),
        "affiliate_conversions",
        type_="unique",
    )
    for col in ("updated_at", "source", "platform_id", "order_amount_paise", "transaction_id"):
        op.drop_column("affiliate_conversions", col)
    op.drop_table("affiliate_programs")
