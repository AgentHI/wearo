"""Allow consumer designs to use variable credit amounts.

Revision ID: 20261229_0114
Revises: 20261212_0113
Created: 2026-12-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261229_0114"
down_revision: str | None = "20261212_0113"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_consumer_designs_credits", "consumer_designs", type_="check")
    op.create_check_constraint(
        "ck_consumer_designs_credits",
        "consumer_designs",
        "free_credits_used BETWEEN 0 AND 3 AND paid_credits_used BETWEEN 0 AND 3 "
        "AND free_credits_used + paid_credits_used BETWEEN 0 AND 3",
    )


def downgrade() -> None:
    op.drop_constraint("ck_consumer_designs_credits", "consumer_designs", type_="check")
    op.create_check_constraint(
        "ck_consumer_designs_credits",
        "consumer_designs",
        "free_credits_used BETWEEN 0 AND 3 AND paid_credits_used BETWEEN 0 AND 3 "
        "AND free_credits_used + paid_credits_used IN (0,3)",
    )
