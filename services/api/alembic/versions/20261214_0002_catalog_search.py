"""catalog search: pg_trgm, products.search_text, golden norm_key uniqueness

Revision ID: 0002_catalog_search
Revises: 0001_core_schema
Create Date: 2026-12-14 15:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_catalog_search"
down_revision: str | None = "0001_core_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.add_column(
        "products", sa.Column("search_text", sa.Text(), server_default="", nullable=False)
    )
    op.create_index(
        "ix_products_search_trgm",
        "products",
        ["search_text"],
        postgresql_using="gin",
        postgresql_ops={"search_text": "gin_trgm_ops"},
    )
    op.create_index(
        "uq_products_golden_norm_key",
        "products",
        ["norm_key"],
        unique=True,
        postgresql_where=sa.text("is_golden"),
    )


def downgrade() -> None:
    op.drop_index("uq_products_golden_norm_key", table_name="products")
    op.drop_index("ix_products_search_trgm", table_name="products")
    op.drop_column("products", "search_text")
