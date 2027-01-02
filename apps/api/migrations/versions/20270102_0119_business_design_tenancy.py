# ruff: noqa: E501
"""Scope Design Studio records to a business tenant when created by a boutique.

Revision ID: 20270102_0119
Revises: 20270101_0118
Created: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20270102_0119"
down_revision: str | None = "20270101_0118"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)

TABLE_POLICIES: dict[str, dict[str, object]] = {
    "consumer_designs": {
        "classification": "private",
        "owner_columns": ["account_id", "tenant_id", "principal_id"],
    },
}


def upgrade() -> None:
    op.add_column("consumer_designs", sa.Column("tenant_id", UUID, nullable=True))
    op.create_foreign_key(
        "fk_consumer_designs_tenant_account",
        "consumer_designs",
        "business_tenants",
        ["tenant_id", "account_id"],
        ["tenant_id", "account_id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "ix_consumer_designs_tenant_created",
        "consumer_designs",
        ["tenant_id", "created_at"],
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )
    op.drop_constraint("uq_consumer_designs_account_key", "consumer_designs", type_="unique")
    op.execute(
        """
        CREATE UNIQUE INDEX uq_consumer_designs_owner_key
        ON consumer_designs (
            account_id,
            COALESCE(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid),
            idempotency_key
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX uq_consumer_designs_owner_key")
    op.create_unique_constraint(
        "uq_consumer_designs_account_key", "consumer_designs", ["account_id", "idempotency_key"]
    )
    op.drop_index(
        "ix_consumer_designs_tenant_created",
        table_name="consumer_designs",
        postgresql_where=sa.text("tenant_id IS NOT NULL"),
    )
    op.drop_constraint("fk_consumer_designs_tenant_account", "consumer_designs", type_="foreignkey")
    op.drop_column("consumer_designs", "tenant_id")
