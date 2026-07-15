"""remove otp column from otp verifications

Revision ID: 5d72cba0360f
Revises: 0bd39a8dd5e3
Create Date: 2026-07-09 16:28:13.985578

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5d72cba0360f'
down_revision: Union[str, Sequence[str], None] = '0bd39a8dd5e3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("otp_verifications", "otp")


def downgrade() -> None:
    op.add_column(
        "otp_verifications",
        sa.Column("otp", sa.String(length=6), nullable=False)
    )