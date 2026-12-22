"""accuracy loop: verification-to-quote link, contributors, admin alerts

Revision ID: 0006_accuracy
Revises: 0005_compare
Create Date: 2026-12-23 04:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_accuracy"
down_revision: str | None = "0005_compare"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLATFORM = postgresql.ENUM(name="platform_id", create_type=False)


def upgrade() -> None:
    op.add_column(
        "verifications",
        sa.Column(
            "quote_option_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("quote_options.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("verifications", sa.Column("quote_link", sa.String(16), nullable=True))
    op.add_column("verifications", sa.Column("item_overlap", sa.Float(), nullable=True))
    op.create_index(
        "ix_verifications_matched",
        "verifications",
        ["created_at"],
        postgresql_where=sa.text("status = 'matched' AND error_paise IS NOT NULL"),
    )
    op.create_table(
        "contributors",
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=False),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("score", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("contributions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("agreements", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("outliers", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "admin_alerts",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("platform_id", PLATFORM, sa.ForeignKey("platforms.id"), nullable=True),
        sa.Column("scope", sa.String(80), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "uq_admin_alerts_open",
        "admin_alerts",
        ["kind", "platform_id", "scope"],
        unique=True,
        postgresql_where=sa.text("resolved_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_admin_alerts_open", table_name="admin_alerts")
    op.drop_table("admin_alerts")
    op.drop_table("contributors")
    op.drop_index("ix_verifications_matched", table_name="verifications")
    op.drop_column("verifications", "item_overlap")
    op.drop_column("verifications", "quote_link")
    op.drop_column("verifications", "quote_option_id")
