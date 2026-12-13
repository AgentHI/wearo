"""Add private category-specific consumer measurements.

Revision ID: 20261212_0113
Revises: 20261212_0112
Created: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0113"
down_revision: str | None = "20261212_0112"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_POLICIES: dict[str, dict[str, object]] = {
    "consumer_measurements": {"classification": "private", "owner_columns": ["account_id"]},
}


def upgrade() -> None:
    op.create_table(
        "consumer_measurements",
        sa.Column(
            "measurement_id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("person_name", sa.String(120), nullable=False),
        sa.Column("unit", sa.String(4), nullable=False, server_default="CM"),
        sa.Column("measurements", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "category IN ('BLOUSE','SAREE','KURTI','LEHENGA','DRESS','T_SHIRT','OTHER')",
            name="ck_consumer_measurements_category",
        ),
        sa.CheckConstraint("unit = 'CM'", name="ck_consumer_measurements_unit"),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.account_id"],
            name="fk_consumer_measurements_account",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "account_id", "category", name="uq_consumer_measurements_account_category"
        ),
    )
    op.create_index(
        "ix_consumer_measurements_owner_updated",
        "consumer_measurements",
        ["account_id", "updated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_consumer_measurements_owner_updated", table_name="consumer_measurements")
    op.drop_table("consumer_measurements")
