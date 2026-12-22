"""savings: entries, alerts throttle, push tokens, households, notification log

Revision ID: 0007_savings
Revises: 0006_accuracy
Create Date: 2026-12-23 06:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_savings"
down_revision: str | None = "0006_accuracy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLATFORM = postgresql.ENUM(name="platform_id", create_type=False)
UUID = sa.Uuid(as_uuid=False)


def _now() -> sa.Column[sa.DateTime]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.add_column(
        "alerts",
        sa.Column("condition_met", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("alerts", sa.Column("last_notified_at", sa.DateTime(timezone=True)))
    op.add_column(
        "alerts",
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_alerts_active", "alerts", ["product_id", "pincode"], postgresql_where=sa.text("active")
    )
    op.create_table(
        "push_tokens",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token", sa.String(255), nullable=False, unique=True),
        sa.Column("platform", sa.String(16), nullable=False),
        _now(),
    )
    op.create_index("ix_push_tokens_user", "push_tokens", ["user_id"])
    op.create_table(
        "notification_log",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("ref", sa.String(64), nullable=False),
        sa.Column(
            "sent_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "uq_notification_log", "notification_log", ["user_id", "kind", "ref"], unique=True
    )
    op.create_table(
        "household_members",
        sa.Column(
            "household_id",
            UUID,
            sa.ForeignKey("households.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column(
            "joined_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("uq_household_members_user", "household_members", ["user_id"], unique=True)
    op.create_table(
        "household_invites",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "household_id",
            UUID,
            sa.ForeignKey("households.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "created_by", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_by", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        _now(),
    )
    op.create_table(
        "savings_entries",
        sa.Column(
            "verification_id",
            UUID,
            sa.ForeignKey("verifications.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("platform_id", PLATFORM, sa.ForeignKey("platforms.id"), nullable=False),
        sa.Column("fees_paid_paise", sa.BigInteger(), nullable=False),
        sa.Column("avoidable_fees_paise", sa.BigInteger(), nullable=False),
        sa.Column("savings_paise", sa.BigInteger(), nullable=False),
        sa.Column("fee_types", postgresql.JSONB(), nullable=False),
        sa.Column("baseline_platform", sa.String(32)),
        sa.Column("baseline_expected_paise", sa.BigInteger()),
        sa.Column("actual_total_paise", sa.BigInteger(), nullable=False),
        _now(),
    )
    op.create_index("ix_savings_entries_user_month", "savings_entries", ["user_id", "month"])


def downgrade() -> None:
    op.drop_table("savings_entries")
    op.drop_table("household_invites")
    op.drop_table("household_members")
    op.drop_table("notification_log")
    op.drop_table("push_tokens")
    op.drop_index("ix_alerts_active", table_name="alerts")
    op.drop_column("alerts", "created_at")
    op.drop_column("alerts", "last_notified_at")
    op.drop_column("alerts", "condition_met")
