# ruff: noqa: E501
"""Add private B2C apparel designs retained for one year.

Revision ID: 20261212_0112
Revises: 20261204_0111
Created: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0112"
down_revision: str | None = "20261204_0111"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_POLICIES: dict[str, dict[str, object]] = {
    "consumer_designs": {
        "classification": "private",
        "owner_columns": ["account_id", "principal_id"],
    },
}

UUID = postgresql.UUID(as_uuid=True)
TIMESTAMP = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.drop_constraint("ck_media_assets_purpose", "media_assets", type_="check")
    op.create_check_constraint(
        "ck_media_assets_purpose",
        "media_assets",
        "purpose IN ('PERSON_SOURCE', 'PRODUCT_SOURCE', 'RENDER_RESULT', "
        "'BUSINESS_LOGO', 'ADVERTISEMENT', 'SMART_AD', 'DESIGN_REFERENCE', 'DESIGN_RESULT')",
    )
    op.create_table(
        "consumer_designs",
        sa.Column("design_id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("account_id", UUID, nullable=False),
        sa.Column("principal_id", UUID, nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("prompt", sa.String(2000), nullable=False),
        sa.Column(
            "customization",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("reference_asset_ids", postgresql.JSONB(), nullable=False),
        sa.Column("result_asset_id", UUID),
        sa.Column("status", sa.String(16), nullable=False, server_default="GENERATING"),
        sa.Column("failure_code", sa.String(100)),
        sa.Column("provider", sa.String(40)),
        sa.Column("model", sa.String(120)),
        sa.Column("provider_request_id", sa.String(200)),
        sa.Column("provider_usage", postgresql.JSONB()),
        sa.Column("free_credits_used", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("paid_credits_used", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("token_cost", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("expires_at", TIMESTAMP, nullable=False),
        sa.Column("created_at", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "category IN ('BLOUSE','SAREE','KURTI','LEHENGA','DRESS','T_SHIRT','OTHER')",
            name="ck_consumer_designs_category",
        ),
        sa.CheckConstraint(
            "status IN ('GENERATING','READY','FAILED','DELETED')",
            name="ck_consumer_designs_status",
        ),
        sa.CheckConstraint(
            "free_credits_used BETWEEN 0 AND 3 AND paid_credits_used BETWEEN 0 AND 3 "
            "AND free_credits_used + paid_credits_used IN (0,3)",
            name="ck_consumer_designs_credits",
        ),
        sa.CheckConstraint("token_cost >= 0", name="ck_consumer_designs_tokens"),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.account_id"],
            name="fk_consumer_designs_account",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["principal_id", "account_id"],
            ["principals.principal_id", "principals.account_id"],
            name="fk_consumer_designs_principal_account",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["result_asset_id", "account_id"],
            ["media_assets.asset_id", "media_assets.account_id"],
            name="fk_consumer_designs_result_asset",
        ),
        sa.UniqueConstraint(
            "account_id", "idempotency_key", name="uq_consumer_designs_account_key"
        ),
    )
    op.create_index(
        "ix_consumer_designs_owner_created", "consumer_designs", ["account_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_consumer_designs_owner_created", table_name="consumer_designs")
    op.drop_table("consumer_designs")
    op.drop_constraint("ck_media_assets_purpose", "media_assets", type_="check")
    op.create_check_constraint(
        "ck_media_assets_purpose",
        "media_assets",
        "purpose IN ('PERSON_SOURCE', 'PRODUCT_SOURCE', 'RENDER_RESULT', "
        "'BUSINESS_LOGO', 'ADVERTISEMENT', 'SMART_AD')",
    )
