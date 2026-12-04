"""Add service-expiry and suspension lifecycle email templates.

Revision ID: 20261204_0111
Revises: 20261204_0110
Created: 2026-12-04
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261204_0111"
down_revision: str | None = "20261204_0110"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO communication_templates
          (template_id, channel, template_key, category, display_name, subject, body,
           signature, status)
        VALUES
          (gen_random_uuid(), 'EMAIL', 'BILLING_SERVICE_EXPIRING_IN_WEEK', 'BILLING',
           'Service expiring in one week',
           'Your Wearo service expires in one week',
           'Hello {{name}},\n\nYour Wearo platform service is due to expire on {{due_date}}. '
           'Renew your service to keep try-ons available without interruption.\n\n'
           'Amount due: {{amount_due}}.',
           'Wearo.ai Billing', 'ACTIVE'),
          (gen_random_uuid(), 'EMAIL', 'BILLING_SERVICE_EXPIRING_TODAY', 'BILLING',
           'Service expiring today',
           'Your Wearo service expires today',
           'Hello {{name}},\n\nYour Wearo platform service expires today. Renew now to keep '
           'try-ons available without interruption.\n\nAmount due: {{amount_due}}.',
           'Wearo.ai Billing', 'ACTIVE'),
          (gen_random_uuid(), 'EMAIL', 'BILLING_SUSPENSION_IN_WEEK', 'BILLING',
           'Service suspension in one week',
           'Renew today to avoid a Wearo service suspension',
           'Hello {{name}},\n\nYour payment is due today. If it remains unpaid, your Wearo '
           'platform service is scheduled for suspension on {{suspension_date}}. Renew today '
           'to avoid a break in try-ons.\n\nAmount due: {{amount_due}}.',
           'Wearo.ai Billing', 'ACTIVE'),
          (gen_random_uuid(), 'EMAIL', 'BILLING_SERVICE_SUSPENDED_TODAY', 'BILLING',
           'Service suspended today',
           'Your Wearo service has been suspended',
           'Hello {{name}},\n\nYour Wearo platform service has been suspended today because '
           'payment remains outstanding. Renew now to restore access and resume try-ons.\n\n'
           'Amount due: {{amount_due}}.',
           'Wearo.ai Billing', 'ACTIVE');
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM communication_templates
        WHERE channel='EMAIL' AND template_key IN (
          'BILLING_SERVICE_EXPIRING_IN_WEEK',
          'BILLING_SERVICE_EXPIRING_TODAY',
          'BILLING_SUSPENSION_IN_WEEK',
          'BILLING_SERVICE_SUSPENDED_TODAY'
        );
        """
    )
