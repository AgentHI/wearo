# ruff: noqa: E501
"""Add display names to Design Studio records.

Revision ID: 20270102_0120
Revises: 20270102_0119
Created: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20270102_0120"
down_revision: str | None = "20270102_0119"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "consumer_designs",
        sa.Column("name", sa.String(160), nullable=False, server_default="Untitled design"),
    )
    op.alter_column("consumer_designs", "name", server_default=None)


def downgrade() -> None:
    op.drop_column("consumer_designs", "name")
