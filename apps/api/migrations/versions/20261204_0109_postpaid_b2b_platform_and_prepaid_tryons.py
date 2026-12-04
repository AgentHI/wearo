"""Separate postpaid B2B platform billing from prepaid try-on credits.

Revision ID: 20261204_0109
Revises: 20261204_0108
Created: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261204_0109"
down_revision: str | None = "20261204_0108"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
TIMESTAMP = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "b2b_tryon_prices",
        sa.Column(
            "b2b_tryon_price_id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("business_type", sa.String(32), nullable=False),
        sa.Column("price_minor", sa.BigInteger(), nullable=False),
        sa.Column("try_on_token_cost", sa.BigInteger(), nullable=False, server_default="1"),
        sa.Column("gst_basis_points", sa.Integer(), nullable=False),
        sa.Column("effective_from", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.Column("effective_until", TIMESTAMP),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("created_at", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("price_minor > 0", name="ck_b2b_tryon_price_positive"),
        sa.CheckConstraint("try_on_token_cost > 0", name="ck_b2b_tryon_token_cost_positive"),
        sa.CheckConstraint("gst_basis_points BETWEEN 0 AND 10000", name="ck_b2b_tryon_gst"),
        sa.CheckConstraint(
            "effective_until IS NULL OR effective_until > effective_from",
            name="ck_b2b_tryon_price_window",
        ),
    )
    op.create_index(
        "uq_b2b_tryon_price_active_business_type",
        "b2b_tryon_prices",
        ["business_type"],
        unique=True,
        postgresql_where=sa.text("effective_until IS NULL"),
    )
    # Preserve every currently active B2B rate as the initial independent credit price.
    op.execute(
        """INSERT INTO b2b_tryon_prices
           (business_type, price_minor, try_on_token_cost, gst_basis_points,
            effective_from, reason)
           SELECT business_type, try_on_price_minor, try_on_token_cost, gst_basis_points,
                  effective_from, 'Migrated from B2B platform pricing.'
           FROM platform_pricing_settings
           WHERE effective_until IS NULL AND try_on_price_minor > 0"""
    )

    op.create_table(
        "business_store_fee_periods",
        sa.Column(
            "store_fee_period_id",
            UUID,
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("store_id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("account_id", UUID, nullable=False),
        sa.Column("monthly_fee_minor", sa.BigInteger(), nullable=False),
        sa.Column("gst_basis_points", sa.Integer(), nullable=False),
        sa.Column("active_from", TIMESTAMP, nullable=False),
        sa.Column("active_until", TIMESTAMP),
        sa.Column("created_at", TIMESTAMP, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("monthly_fee_minor >= 0", name="ck_store_fee_period_amount"),
        sa.CheckConstraint("gst_basis_points BETWEEN 0 AND 10000", name="ck_store_fee_period_gst"),
        sa.CheckConstraint(
            "active_until IS NULL OR active_until > active_from", name="ck_store_fee_period_window"
        ),
        sa.ForeignKeyConstraint(["store_id"], ["business_stores.store_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["business_tenants.tenant_id", "business_tenants.account_id"],
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_store_fee_period_open",
        "business_store_fee_periods",
        ["tenant_id", "account_id", "active_until"],
    )

    # Billing begins at migration for previously active stores; it never
    # creates retrospective charges.
    op.execute(
        """INSERT INTO business_store_fee_periods
           (store_id, tenant_id, account_id, monthly_fee_minor, gst_basis_points, active_from)
           SELECT store.store_id, store.tenant_id, store.account_id,
                  pricing.monthly_fee_minor, pricing.gst_basis_points, now()
           FROM business_stores store
           JOIN business_profiles profile
             ON profile.tenant_id=store.tenant_id AND profile.account_id=store.account_id
           JOIN LATERAL (
             SELECT monthly_fee_minor, gst_basis_points
             FROM platform_pricing_settings
             WHERE business_type=profile.operating_profile AND effective_until IS NULL
             ORDER BY effective_from DESC LIMIT 1
           ) pricing ON true
           WHERE store.status='ACTIVE'"""
    )

    op.add_column("payment_orders", sa.Column("due_at", TIMESTAMP))
    op.add_column("payment_orders", sa.Column("billing_period_start", TIMESTAMP))
    op.add_column("payment_orders", sa.Column("billing_period_end", TIMESTAMP))
    op.create_index("ix_payment_orders_billing_due", "payment_orders", ["tenant_id", "due_at"])
    op.create_index(
        "uq_payment_orders_platform_billing_period",
        "payment_orders",
        ["tenant_id", "billing_period_start"],
        unique=True,
        postgresql_where=sa.text("revenue_type = 'SUBSCRIPTION'"),
    )
    # A prepaid B2B try-on purchase is deliberately not tied to a platform-fee
    # price row.  Platform invoices still retain their immutable platform price
    # reference; consumer and legacy token orders retain their package reference.
    op.drop_constraint("ck_payment_orders_one_purchase", "payment_orders", type_="check")
    op.create_check_constraint(
        "ck_payment_orders_one_purchase",
        "payment_orders",
        "(revenue_type = 'B2B_TRYON_CREDITS' AND pack_id IS NULL "
        "AND retail_package_id IS NULL AND platform_pricing_id IS NULL) OR "
        "(revenue_type <> 'B2B_TRYON_CREDITS' AND "
        "((pack_id IS NOT NULL)::int + (retail_package_id IS NOT NULL)::int "
        "+ (platform_pricing_id IS NOT NULL)::int) = 1)",
    )
    op.drop_constraint("ck_payment_orders_revenue_type", "payment_orders", type_="check")
    op.create_check_constraint(
        "ck_payment_orders_revenue_type",
        "payment_orders",
        "revenue_type IN ('SUBSCRIPTION', 'TOKEN_PURCHASE', 'B2B_CHECKOUT', 'B2B_TRYON_CREDITS')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_payment_orders_revenue_type", "payment_orders", type_="check")
    op.create_check_constraint(
        "ck_payment_orders_revenue_type",
        "payment_orders",
        "revenue_type IN ('SUBSCRIPTION', 'TOKEN_PURCHASE', 'B2B_CHECKOUT')",
    )
    op.drop_constraint("ck_payment_orders_one_purchase", "payment_orders", type_="check")
    op.create_check_constraint(
        "ck_payment_orders_one_purchase",
        "payment_orders",
        "((pack_id IS NOT NULL)::int + (retail_package_id IS NOT NULL)::int "
        "+ (platform_pricing_id IS NOT NULL)::int) = 1",
    )
    op.drop_index("ix_payment_orders_billing_due", table_name="payment_orders")
    op.drop_index("uq_payment_orders_platform_billing_period", table_name="payment_orders")
    op.drop_column("payment_orders", "billing_period_end")
    op.drop_column("payment_orders", "billing_period_start")
    op.drop_column("payment_orders", "due_at")
    op.drop_index("ix_store_fee_period_open", table_name="business_store_fee_periods")
    op.drop_table("business_store_fee_periods")
    op.drop_index("uq_b2b_tryon_price_active_business_type", table_name="b2b_tryon_prices")
    op.drop_table("b2b_tryon_prices")
