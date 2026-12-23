"""Release: feature flags and the city waitlist.

Revision ID: 0012_release
Revises: 0011_privacy
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_release"
down_revision: str | None = "0011_privacy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "feature_flags",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_by", sa.String(120), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "waitlist",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("user_id", sa.Uuid(as_uuid=False)),
        sa.Column("pincode", sa.String(6), nullable=False),
        sa.Column("city", sa.String(120)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_waitlist_user_id_users"), ondelete="CASCADE"
        ),
        sa.CheckConstraint("pincode ~ '^[1-9][0-9]{5}$'", name=op.f("ck_waitlist_pincode_format")),
        sa.UniqueConstraint("user_id", "pincode", name=op.f("uq_waitlist_user_id_pincode")),
    )
    op.create_index("ix_waitlist_city", "waitlist", ["city"])


def downgrade() -> None:
    op.drop_index("ix_waitlist_city", table_name="waitlist")
    op.drop_table("waitlist")
    op.drop_table("feature_flags")
