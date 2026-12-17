"""add product_type column to purchase_items

Revision ID: 0004_add_product_type
Revises: 0003_add_item_unit
Create Date: 2026-12-17 12:48:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_add_product_type"
down_revision: Union[str, Sequence[str], None] = "0003_add_item_unit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "purchase_items",
        sa.Column("product_type", sa.String(length=80), nullable=True),
    )
    op.create_index(
        op.f("ix_purchase_items_product_type"),
        "purchase_items",
        ["product_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_purchase_items_product_type"), table_name="purchase_items")
    op.drop_column("purchase_items", "product_type")
