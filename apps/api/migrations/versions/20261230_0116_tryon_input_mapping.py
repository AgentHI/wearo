"""Persist explicit try-on choices and clothing slot mapping.

Revision ID: 20261230_0116
Revises: 20261230_0115
Created: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261230_0116"
down_revision: str | None = "20261230_0115"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_POLICIES: dict[str, dict[str, object]] = {}


def upgrade() -> None:
    op.add_column("render_quotes", sa.Column("tryon_gender", sa.String(8)))
    op.add_column("render_quotes", sa.Column("tryon_type", sa.String(32)))
    op.create_check_constraint(
        "ck_render_quotes_tryon_gender",
        "render_quotes",
        "tryon_gender IS NULL OR tryon_gender IN ('male', 'female')",
    )
    op.create_check_constraint(
        "ck_render_quotes_tryon_type",
        "render_quotes",
        "tryon_type IS NULL OR tryon_type IN "
        "('SINGLE_GARMENT','SAREE_OUTFIT','TOP_BOTTOM','SHIRT_PANTS',"
        "'KURTA_BOTTOM','JACKET_TROUSERS','DRESS','JEWELLERY')",
    )
    op.add_column("render_quote_items", sa.Column("role", sa.String(32)))
    op.create_check_constraint(
        "ck_render_quote_items_role",
        "render_quote_items",
        "role IS NULL OR role IN "
        "('main','saree','blouse','pallu','top','bottom','shirt','pants',"
        "'kurta','jacket','trousers','dress','jewellery')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_render_quote_items_role", "render_quote_items", type_="check")
    op.drop_column("render_quote_items", "role")
    op.drop_constraint("ck_render_quotes_tryon_type", "render_quotes", type_="check")
    op.drop_constraint("ck_render_quotes_tryon_gender", "render_quotes", type_="check")
    op.drop_column("render_quotes", "tryon_type")
    op.drop_column("render_quotes", "tryon_gender")
