"""add tenants table

Revision ID: 0bd39a8dd5e3
Revises: f7175d3e03c3
Create Date: 2026-07-09
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0bd39a8dd5e3"
down_revision: Union[str, Sequence[str], None] = "f7175d3e03c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.Integer(), primary_key=True, index=True),
        sa.Column("organization_name", sa.String(length=255), nullable=False),
        sa.Column("admin_email", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=True),
        sa.UniqueConstraint("admin_email")
    )


def downgrade() -> None:
    op.drop_table("tenants")