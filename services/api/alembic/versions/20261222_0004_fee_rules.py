"""fee rules: one active set per scope, immutable published versions, fee drift alerts

Revision ID: 0004_fee_rules
Revises: 0003_ingest
Create Date: 2026-12-22 19:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_fee_rules"
down_revision: str | None = "0003_ingest"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_fee_rule_sets_one_active_per_scope",
        "fee_rule_sets",
        ["platform_id", "scope_city", "scope_pincodes"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    # Published (active/retired) versions are immutable: only status and effective_to may change.
    op.execute(
        """
        CREATE FUNCTION fee_rule_sets_immutable() RETURNS trigger AS $$
        BEGIN
          IF OLD.status <> 'draft' AND (
               NEW.config IS DISTINCT FROM OLD.config
            OR NEW.version IS DISTINCT FROM OLD.version
            OR NEW.platform_id IS DISTINCT FROM OLD.platform_id
            OR NEW.scope_city IS DISTINCT FROM OLD.scope_city
            OR NEW.scope_pincodes IS DISTINCT FROM OLD.scope_pincodes
            OR NEW.effective_from IS DISTINCT FROM OLD.effective_from) THEN
            RAISE EXCEPTION 'fee rule set % is % and cannot be edited; create a new version',
              OLD.version, OLD.status;
          END IF;
          IF OLD.status = 'retired' AND NEW.status <> 'retired' THEN
            RAISE EXCEPTION 'retired fee rule set % cannot be reactivated', OLD.version;
          END IF;
          RETURN NEW;
        END $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_fee_rule_sets_immutable BEFORE UPDATE ON fee_rule_sets "
        "FOR EACH ROW EXECUTE FUNCTION fee_rule_sets_immutable()"
    )
    op.create_table(
        "fee_drift_alerts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "platform_id",
            postgresql.ENUM(name="platform_id", create_type=False),
            sa.ForeignKey("platforms.id"),
            nullable=False,
        ),
        sa.Column("city", sa.String(120), nullable=False),
        sa.Column("fee_type", sa.String(32), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("outside_count", sa.Integer(), nullable=False),
        sa.Column(
            "example_ids", postgresql.ARRAY(sa.String(64)), nullable=False, server_default="{}"
        ),
        sa.Column("rule_set_version", sa.String(32)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_fee_drift_alerts_open",
        "fee_drift_alerts",
        ["platform_id", "city", "fee_type"],
        postgresql_where=sa.text("resolved_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_fee_drift_alerts_open", table_name="fee_drift_alerts")
    op.drop_table("fee_drift_alerts")
    op.execute("DROP TRIGGER trg_fee_rule_sets_immutable ON fee_rule_sets")
    op.execute("DROP FUNCTION fee_rule_sets_immutable()")
    op.drop_index("uq_fee_rule_sets_one_active_per_scope", table_name="fee_rule_sets")
