"""ingest: verification columns for screenshot-text ingestion and the review queue

Revision ID: 0003_ingest
Revises: 0002_catalog_search
Create Date: 2026-12-14 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_ingest"
down_revision: str | None = "0002_catalog_search"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "verifications",
        sa.Column("pincode", sa.String(6), sa.ForeignKey("pincodes.pincode"), nullable=True),
    )
    op.add_column("verifications", sa.Column("captured_at", sa.DateTime(timezone=True)))
    # Redacted OCR blocks; cleared by purge_images after 7 days (parsed facts are kept).
    op.add_column("verifications", sa.Column("raw_blocks", postgresql.JSONB()))
    op.add_column("verifications", sa.Column("parse_confidence", sa.Float()))
    op.add_column(
        "verifications",
        sa.Column("needs_review", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_index(
        "ix_verifications_needs_review",
        "verifications",
        ["created_at"],
        postgresql_where=sa.text("needs_review"),
    )
    op.create_index(
        "ix_verifications_retention",
        "verifications",
        ["created_at"],
        postgresql_where=sa.text("image_key IS NOT NULL OR raw_blocks IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_verifications_retention", table_name="verifications")
    op.drop_index("ix_verifications_needs_review", table_name="verifications")
    for col in ("needs_review", "parse_confidence", "raw_blocks", "captured_at", "pincode"):
        op.drop_column("verifications", col)
