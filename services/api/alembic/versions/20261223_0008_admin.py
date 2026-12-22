"""admin console users (password + TOTP, roles)

Revision ID: 0008_admin
Revises: 0007_savings
Create Date: 2026-12-23 08:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_admin"
down_revision: str | None = "0007_savings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "admin_users",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("totp_secret", sa.String(64), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("role IN ('admin', 'editor')", name=op.f("ck_admin_users_role_valid")),
    )
    op.create_index("uq_admin_users_email", "admin_users", [sa.text("lower(email)")], unique=True)


def downgrade() -> None:
    op.drop_index("uq_admin_users_email", table_name="admin_users")
    op.drop_table("admin_users")
