"""Add the shared blouse pre-catalogue and generated image metadata.

Revision ID: 20270101_0118
Revises: 20261230_0117
Created: 2027-01-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20270101_0118"
down_revision: str | None = "20261230_0117"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_POLICIES: dict[str, dict[str, object]] = {
    "blouse_catalogue_items": {"classification": "public", "owner_columns": []},
    "blouse_catalogue_images": {"classification": "public", "owner_columns": []},
}

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB()
TIMESTAMP = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "blouse_catalogue_items",
        sa.Column(
            "item_id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column("model_code", sa.String(32), nullable=False),
        sa.Column("generation_batch", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("catalogue_group", sa.String(48), nullable=False),
        sa.Column("silhouette", sa.String(48), nullable=False),
        sa.Column("neckline", sa.String(48), nullable=False),
        sa.Column("sleeve", sa.String(48), nullable=False),
        sa.Column("back_style", sa.String(48), nullable=False),
        sa.Column("embellishment", sa.String(48), nullable=False),
        sa.Column(
            "recommended_fabrics", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("colourway", JSONB, nullable=False),
        sa.Column("search_terms", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("attributes", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("approval_state", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("image_state", sa.String(16), nullable=False, server_default="NOT_GENERATED"),
        sa.Column("generation_model", sa.String(80)),
        sa.Column("generation_prompt", sa.Text()),
        sa.Column(
            "generation_metadata", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("created_at", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "approval_state IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_blouse_catalogue_items_approval_state",
        ),
        sa.CheckConstraint(
            "image_state IN ('NOT_GENERATED', 'GENERATING', 'READY', 'FAILED')",
            name="ck_blouse_catalogue_items_image_state",
        ),
        sa.CheckConstraint(
            "generation_batch > 0", name="ck_blouse_catalogue_items_generation_batch_positive"
        ),
        sa.UniqueConstraint("model_code", name="uq_blouse_catalogue_items_model_code"),
    )

    op.create_table(
        "blouse_catalogue_images",
        sa.Column(
            "image_id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column("item_id", UUID, nullable=False),
        sa.Column("view_type", sa.String(16), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("image_url", sa.Text(), nullable=False),
        sa.Column("mime_type", sa.String(48), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("generation_model", sa.String(80), nullable=False),
        sa.Column("generation_prompt", sa.Text(), nullable=False),
        sa.Column(
            "generation_metadata", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("created_at", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "view_type IN ('FRONT', 'BACK', 'SIDE', 'DETAIL', 'SHEET')",
            name="ck_blouse_catalogue_images_view_type",
        ),
        sa.CheckConstraint("width > 0", name="ck_blouse_catalogue_images_width_positive"),
        sa.CheckConstraint("height > 0", name="ck_blouse_catalogue_images_height_positive"),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["blouse_catalogue_items.item_id"],
            name="fk_blouse_catalogue_images_item",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "item_id", "view_type", name="uq_blouse_catalogue_images_item_view"
        ),
    )

    op.create_index(
        "ix_blouse_catalogue_items_generation_batch",
        "blouse_catalogue_items",
        ["generation_batch"],
    )
    op.create_index(
        "ix_blouse_catalogue_items_group",
        "blouse_catalogue_items",
        ["catalogue_group"],
    )
    op.create_index(
        "ix_blouse_catalogue_items_approval_state",
        "blouse_catalogue_items",
        ["approval_state"],
    )
    op.create_index(
        "ix_blouse_catalogue_items_image_state",
        "blouse_catalogue_items",
        ["image_state"],
    )
    op.create_index(
        "ix_blouse_catalogue_items_search_terms",
        "blouse_catalogue_items",
        ["search_terms"],
        postgresql_using="gin",
    )
    op.create_index(
        "ix_blouse_catalogue_images_item",
        "blouse_catalogue_images",
        ["item_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_blouse_catalogue_images_item", table_name="blouse_catalogue_images")
    op.drop_index("ix_blouse_catalogue_items_search_terms", table_name="blouse_catalogue_items")
    op.drop_index("ix_blouse_catalogue_items_image_state", table_name="blouse_catalogue_items")
    op.drop_index(
        "ix_blouse_catalogue_items_approval_state", table_name="blouse_catalogue_items"
    )
    op.drop_index("ix_blouse_catalogue_items_group", table_name="blouse_catalogue_items")
    op.drop_index(
        "ix_blouse_catalogue_items_generation_batch", table_name="blouse_catalogue_items"
    )
    op.drop_table("blouse_catalogue_images")
    op.drop_table("blouse_catalogue_items")
