"""compare: quote options keep excluded options and their full detail

Revision ID: 0005_compare
Revises: 0004_fee_rules
Create Date: 2026-12-23 02:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_compare"
down_revision: str | None = "0004_fee_rules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("quote_options", "rank", existing_type=sa.Integer(), nullable=True)
    op.add_column("quote_options", sa.Column("excluded_reason", sa.String(40), nullable=True))
    op.add_column(
        "quote_options",
        sa.Column("detail", postgresql.JSONB(), nullable=False, server_default="{}"),
    )
    op.create_check_constraint(
        op.f("ck_quote_options_ranked_or_excluded"),
        "quote_options",
        "(rank IS NULL) = (excluded_reason IS NOT NULL)",
    )
    op.create_index("ix_quotes_user_created", "quotes", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_quotes_user_created", table_name="quotes")
    op.drop_constraint(op.f("ck_quote_options_ranked_or_excluded"), "quote_options", type_="check")
    op.drop_column("quote_options", "detail")
    op.drop_column("quote_options", "excluded_reason")
    op.execute("DELETE FROM quote_options WHERE rank IS NULL")
    op.alter_column("quote_options", "rank", existing_type=sa.Integer(), nullable=False)
