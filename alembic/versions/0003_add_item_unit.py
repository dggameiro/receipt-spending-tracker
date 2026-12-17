"""add unit column to purchase_items

Revision ID: 0003_add_item_unit
Revises: 0002_add_discount
Create Date: 2026-12-17 12:28:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_add_item_unit"
down_revision: Union[str, Sequence[str], None] = "0002_add_discount"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "purchase_items",
        sa.Column("unit", sa.String(length=20), nullable=False, server_default="UN"),
    )


def downgrade() -> None:
    op.drop_column("purchase_items", "unit")
