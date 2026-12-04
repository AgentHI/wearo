"""Separate prepaid business platform fees from try-on token purchases.

Revision ID: 20261129_0107
Revises: 20261128_0106
Created: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "20261129_0107"
down_revision: str | None = "20261128_0106"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    # A platform-fee order is not a token pack, so it needs its own immutable
    # price reference.  The payment-order snapshot remains the source of truth
    # for the charged amount and tax.
    op.add_column("payment_orders", sa.Column("platform_pricing_id", UUID))
    op.create_foreign_key(
        "fk_payment_orders_platform_pricing",
        "payment_orders",
        "platform_pricing_settings",
        ["platform_pricing_id"],
        ["pricing_id"],
    )
    op.drop_constraint("ck_payment_orders_one_package", "payment_orders", type_="check")
    op.create_check_constraint(
        "ck_payment_orders_one_purchase",
        "payment_orders",
        "((pack_id IS NOT NULL)::int + (retail_package_id IS NOT NULL)::int "
        "+ (platform_pricing_id IS NOT NULL)::int) = 1",
    )
    op.add_column(
        "business_subscriptions",
        sa.Column("platform_fee_payment_order_id", UUID),
    )
    op.create_index(
        "ix_business_subscriptions_platform_fee_payment",
        "business_subscriptions",
        ["platform_fee_payment_order_id"],
    )

    # Platform-fee receipts are legitimate payments but do not credit tokens.
    op.drop_constraint("ck_payment_receipts_tokens", "payment_receipts", type_="check")
    op.create_check_constraint(
        "ck_payment_receipts_tokens",
        "payment_receipts",
        "tokens_credited >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_payment_receipts_tokens", "payment_receipts", type_="check")
    op.create_check_constraint(
        "ck_payment_receipts_tokens",
        "payment_receipts",
        "tokens_credited > 0",
    )
    op.drop_index(
        "ix_business_subscriptions_platform_fee_payment",
        table_name="business_subscriptions",
    )
    op.drop_column("business_subscriptions", "platform_fee_payment_order_id")
    op.drop_constraint("ck_payment_orders_one_purchase", "payment_orders", type_="check")
    op.create_check_constraint(
        "ck_payment_orders_one_package",
        "payment_orders",
        "(pack_id IS NOT NULL) <> (retail_package_id IS NOT NULL)",
    )
    op.drop_constraint("fk_payment_orders_platform_pricing", "payment_orders", type_="foreignkey")
    op.drop_column("payment_orders", "platform_pricing_id")
