"""Bill business store seats and try-on quantities in one checkout.

Revision ID: 20261204_0108
Revises: 20261129_0107
Created: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261204_0108"
down_revision: str | None = "20261129_0107"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing plans retain their historical token conversion.  The direct
    # customer-facing try-on price starts at zero until an administrator
    # publishes the revised per-store plan.
    op.add_column(
        "platform_pricing_settings",
        sa.Column("try_on_price_minor", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "ck_platform_pricing_tryon_price",
        "platform_pricing_settings",
        "try_on_price_minor >= 0",
    )

    op.add_column(
        "business_subscriptions",
        sa.Column("store_seat_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("business_subscriptions", sa.Column("next_store_seat_count", sa.Integer()))
    op.create_check_constraint(
        "ck_business_subscriptions_store_seats",
        "business_subscriptions",
        "store_seat_count >= 0",
    )
    op.create_check_constraint(
        "ck_business_subscriptions_next_store_seats",
        "business_subscriptions",
        "next_store_seat_count IS NULL OR next_store_seat_count >= 0",
    )

    # The platform pricing ID continues to identify the effective price
    # version. Quantities and line snapshots are copied to the order so later
    # pricing changes cannot alter a quote, receipt, or invoice.
    op.add_column(
        "payment_orders",
        sa.Column("store_seat_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "payment_orders",
        sa.Column("try_on_count", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.add_column(
        "payment_orders",
        sa.Column(
            "line_items",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.create_check_constraint(
        "ck_payment_orders_store_seat_count", "payment_orders", "store_seat_count >= 0"
    )
    op.create_check_constraint(
        "ck_payment_orders_tryon_count", "payment_orders", "try_on_count >= 0"
    )

    op.add_column(
        "invoices",
        sa.Column(
            "line_items",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )

    op.drop_constraint("ck_payment_orders_revenue_type", "payment_orders", type_="check")
    op.create_check_constraint(
        "ck_payment_orders_revenue_type",
        "payment_orders",
        "revenue_type IN ('SUBSCRIPTION', 'TOKEN_PURCHASE', 'B2B_CHECKOUT')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_payment_orders_revenue_type", "payment_orders", type_="check")
    op.create_check_constraint(
        "ck_payment_orders_revenue_type",
        "payment_orders",
        "revenue_type IN ('SUBSCRIPTION', 'TOKEN_PURCHASE')",
    )
    op.drop_column("invoices", "line_items")
    op.drop_constraint("ck_payment_orders_tryon_count", "payment_orders", type_="check")
    op.drop_constraint("ck_payment_orders_store_seat_count", "payment_orders", type_="check")
    op.drop_column("payment_orders", "line_items")
    op.drop_column("payment_orders", "try_on_count")
    op.drop_column("payment_orders", "store_seat_count")
    op.drop_constraint(
        "ck_business_subscriptions_next_store_seats", "business_subscriptions", type_="check"
    )
    op.drop_constraint(
        "ck_business_subscriptions_store_seats", "business_subscriptions", type_="check"
    )
    op.drop_column("business_subscriptions", "next_store_seat_count")
    op.drop_column("business_subscriptions", "store_seat_count")
    op.drop_constraint(
        "ck_platform_pricing_tryon_price", "platform_pricing_settings", type_="check"
    )
    op.drop_column("platform_pricing_settings", "try_on_price_minor")
