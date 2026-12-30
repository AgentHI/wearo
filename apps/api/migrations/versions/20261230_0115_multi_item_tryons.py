"""Allow a try-on quote to contain up to three wearable assets.

Revision ID: 20261230_0115
Revises: 20261229_0114
Created: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261230_0115"
down_revision: str | None = "20261229_0114"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)

TABLE_POLICIES: dict[str, dict[str, object]] = {
    "render_quote_items": {"classification": "private", "owner_columns": ["account_id"]},
}


def upgrade() -> None:
    op.create_table(
        "render_quote_items",
        sa.Column("quote_id", UUID, nullable=False),
        sa.Column("account_id", UUID, nullable=False),
        sa.Column("item_asset_id", UUID, nullable=False),
        sa.Column("ordinal", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["quote_id"],
            ["render_quotes.quote_id"],
            name="fk_render_quote_items_quote",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "item_asset_id"],
            ["media_assets.account_id", "media_assets.asset_id"],
            name="fk_render_quote_items_asset_account",
        ),
        sa.PrimaryKeyConstraint("quote_id", "ordinal", name="pk_render_quote_items"),
        sa.UniqueConstraint("quote_id", "item_asset_id", name="uq_render_quote_items_asset"),
        sa.CheckConstraint("ordinal BETWEEN 1 AND 3", name="ck_render_quote_items_ordinal"),
    )


def downgrade() -> None:
    op.drop_table("render_quote_items")
