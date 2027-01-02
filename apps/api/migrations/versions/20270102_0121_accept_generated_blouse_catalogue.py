# ruff: noqa: E501
"""Accept blouse catalogue items whose generated sheets are ready.

Revision ID: 20270102_0121
Revises: 20270102_0120
Created: 2027-01-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20270102_0121"
down_revision: str | None = "20270102_0120"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE blouse_catalogue_items
        SET approval_state='APPROVED', updated_at=now()
        WHERE image_state='READY' AND approval_state <> 'APPROVED'
        """
    )


def downgrade() -> None:
    pass
