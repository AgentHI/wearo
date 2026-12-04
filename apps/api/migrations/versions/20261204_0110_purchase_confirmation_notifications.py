"""Add the durable purchase-confirmation email template.

Revision ID: 20261204_0110
Revises: 20261204_0109
Created: 2026-12-04
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261204_0110"
down_revision: str | None = "20261204_0109"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO communication_templates
          (template_id, channel, template_key, category, display_name, subject, body,
           signature, status)
        VALUES
          (gen_random_uuid(), 'EMAIL', 'PAYMENT_CONFIRMED', 'BILLING',
           'Payment confirmed',
           'Your Wearo payment is confirmed — {{receipt_number}}',
           'Hello {{name}},\n\nWe received {{payment_amount}} for {{payment_description}}. '
           'Receipt: {{receipt_number}}.\n\n{{entitlement_summary}}',
           'Wearo.ai Billing', 'ACTIVE');
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM communication_templates
        WHERE channel='EMAIL' AND template_key='PAYMENT_CONFIRMED';
        """
    )
