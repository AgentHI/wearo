"""Add traditional and wedding try-on options.

Revision ID: 20261230_0117
Revises: 20261230_0116
Created: 2026-12-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261230_0117"
down_revision: str | None = "20261230_0116"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_render_quotes_tryon_type", "render_quotes", type_="check")
    op.create_check_constraint(
        "ck_render_quotes_tryon_type",
        "render_quotes",
        "tryon_type IS NULL OR tryon_type IN "
        "('SINGLE_GARMENT','SAREE_OUTFIT','TOP_BOTTOM','SHIRT_PANTS',"
        "'KURTA_BOTTOM','KURTA_PAJAMA','SHERWANI_PAJAMA','JACKET_TROUSERS',"
        "'LEHENGA_OUTFIT','SALWAR_SUIT','DRESS','JEWELLERY')",
    )
    op.drop_constraint("ck_render_quote_items_role", "render_quote_items", type_="check")
    op.create_check_constraint(
        "ck_render_quote_items_role",
        "render_quote_items",
        "role IS NULL OR role IN "
        "('main','saree','blouse','pallu','top','bottom','shirt','pants',"
        "'kurta','pajama','sherwani','stole','jacket','trousers','lehenga',"
        "'choli','dupatta','kameez','salwar','dress','jewellery')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_render_quote_items_role", "render_quote_items", type_="check")
    op.create_check_constraint(
        "ck_render_quote_items_role",
        "render_quote_items",
        "role IS NULL OR role IN "
        "('main','saree','blouse','pallu','top','bottom','shirt','pants',"
        "'kurta','jacket','trousers','dress','jewellery')",
    )
    op.drop_constraint("ck_render_quotes_tryon_type", "render_quotes", type_="check")
    op.create_check_constraint(
        "ck_render_quotes_tryon_type",
        "render_quotes",
        "tryon_type IS NULL OR tryon_type IN "
        "('SINGLE_GARMENT','SAREE_OUTFIT','TOP_BOTTOM','SHIRT_PANTS',"
        "'KURTA_BOTTOM','JACKET_TROUSERS','DRESS','JEWELLERY')",
    )
