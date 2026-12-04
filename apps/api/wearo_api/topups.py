from __future__ import annotations

import hashlib
import hmac
import json
from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Protocol, cast
from uuid import UUID, uuid4

import razorpay
import requests
from razorpay import errors as razorpay_errors
from sqlalchemy import Connection, Engine, text

from .business_platform import RECOMMENDATIONS, OperatingProfile
from .tenant_scope import TenantScopeError, require_tenant_scope


class TopUpError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class GatewayOrder:
    provider_order_id: str
    checkout_url: str
    key_id: str = ""


class PaymentGateway(Protocol):
    key_id: str

    def create_order(
        self, *, order_id: UUID, amount_minor: int, currency: str, idempotency_key: str
    ) -> GatewayOrder: ...


class UnavailablePaymentGateway:
    key_id = ""

    def create_order(self, **_: object) -> GatewayOrder:
        raise TopUpError("PAYMENT_GATEWAY_UNAVAILABLE", "Payment gateway is not configured.")


class HttpPaymentGateway:
    def __init__(self, endpoint: str, api_key: str) -> None:
        self.endpoint = endpoint
        self.api_key = api_key
        self.key_id = ""

    def create_order(
        self, *, order_id: UUID, amount_minor: int, currency: str, idempotency_key: str
    ) -> GatewayOrder:
        try:
            response = requests.post(
                self.endpoint,
                json={
                    "reference": str(order_id),
                    "amount_minor": amount_minor,
                    "currency": currency,
                },
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Idempotency-Key": idempotency_key,
                },
                timeout=10,
            )
            response.raise_for_status()
            body = response.json()
            return GatewayOrder(str(body["order_id"]), str(body["checkout_url"]))
        except (requests.RequestException, KeyError, ValueError, TypeError):
            raise TopUpError(
                "PAYMENT_GATEWAY_UNAVAILABLE", "Payment gateway is temporarily unavailable."
            ) from None


class RazorpayPaymentGateway:
    def __init__(self, key_id: str, key_secret: str) -> None:
        self.key_id = key_id
        self.client = razorpay.Client(auth=(key_id, key_secret))

    def create_order(
        self, *, order_id: UUID, amount_minor: int, currency: str, idempotency_key: str
    ) -> GatewayOrder:
        if amount_minor < 100:
            raise TopUpError("INVALID_PAYMENT_AMOUNT", "Payment amount must be at least 100 paise.")
        try:
            result = self.client.order.create(
                {
                    "amount": amount_minor,
                    "currency": currency,
                    "receipt": str(order_id),
                    "notes": {"idempotency_key": idempotency_key},
                }
            )
            return GatewayOrder(str(result["id"]), "", self.key_id)
        except razorpay_errors.BadRequestError as error:
            message = str(error).casefold()
            if "auth" in message or "key" in message:
                raise TopUpError(
                    "PAYMENT_GATEWAY_AUTH_FAILED", "Payment gateway authentication failed."
                ) from None
            raise TopUpError("PAYMENT_ORDER_REJECTED", "Payment order was rejected.") from None
        except (razorpay_errors.GatewayError, razorpay_errors.ServerError, KeyError, TypeError):
            raise TopUpError(
                "PAYMENT_GATEWAY_UNAVAILABLE", "Payment gateway is temporarily unavailable."
            ) from None

    def fetch_payment(self, payment_id: str) -> dict[str, object]:
        try:
            result = self.client.payment.fetch(payment_id)
            if not isinstance(result, dict):
                raise TypeError
            return cast(dict[str, object], result)
        except razorpay_errors.BadRequestError:
            raise TopUpError("PAYMENT_UNAVAILABLE", "Payment could not be verified.") from None
        except (razorpay_errors.GatewayError, razorpay_errors.ServerError, TypeError):
            raise TopUpError(
                "PAYMENT_GATEWAY_UNAVAILABLE", "Payment gateway is temporarily unavailable."
            ) from None

    def fetch_order_payments(self, order_id: str) -> tuple[dict[str, object], ...]:
        try:
            result = self.client.order.payments(order_id)
            items = result.get("items", []) if isinstance(result, dict) else []
            return tuple(cast(dict[str, object], item) for item in items if isinstance(item, dict))
        except razorpay_errors.BadRequestError:
            raise TopUpError("PAYMENT_UNAVAILABLE", "Payment could not be verified.") from None
        except (razorpay_errors.GatewayError, razorpay_errors.ServerError, TypeError):
            raise TopUpError(
                "PAYMENT_GATEWAY_UNAVAILABLE", "Payment gateway is temporarily unavailable."
            ) from None


def verify_webhook_signature(payload: bytes, signature: str | None, secret: bytes) -> None:
    if not signature or not secret:
        raise TopUpError("INVALID_WEBHOOK_SIGNATURE", "Webhook signature is invalid.")
    expected = hmac.new(secret, payload, hashlib.sha256).hexdigest()
    supplied = signature.removeprefix("sha256=")
    if not hmac.compare_digest(expected, supplied):
        raise TopUpError("INVALID_WEBHOOK_SIGNATURE", "Webhook signature is invalid.")


def verify_payment_signature(order_id: str, payment_id: str, signature: str, secret: bytes) -> None:
    if not order_id or not payment_id or not signature or not secret:
        raise TopUpError("INVALID_PAYMENT_SIGNATURE", "Payment verification fields are required.")
    expected = hmac.new(secret, f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise TopUpError("INVALID_PAYMENT_SIGNATURE", "Payment signature is invalid.")


def estimate_try_ons(
    tokens: int, offerings: tuple[str, ...], rates: dict[str, int]
) -> tuple[dict[str, object], ...]:
    estimates: list[dict[str, object]] = []
    for offering in offerings:
        cost = rates.get(f"{offering}_TRY_ON", rates.get("TRY_ON"))
        estimates.append(
            {
                "offering": offering,
                "token_cost": cost,
                "estimated_try_ons": tokens // cost if cost and cost > 0 else None,
            }
        )
    return tuple(estimates)


def payment_confirmation_details(order: dict[str, object]) -> dict[str, str]:
    """Build the customer-safe summary for a gateway-confirmed purchase email."""
    revenue_type = str(order["revenue_type"])
    purchased_tokens = int(order.get("purchased_tokens") or 0)
    try_on_count = int(order.get("try_on_count") or 0)
    store_seat_count = int(order.get("store_seat_count") or 0)
    amount = f"{str(order['currency']).upper()} {int(order['amount_minor']) / 100:,.2f}"

    if revenue_type == "TOKEN_PURCHASE":
        description = "your Wearo try-on credit purchase"
        entitlement = (
            f"{purchased_tokens:,} token{'s' if purchased_tokens != 1 else ''} "
            "have been added to your Wearo balance."
        )
    elif revenue_type == "B2B_TRYON_CREDITS":
        description = "your prepaid B2B try-on credit purchase"
        entitlement = (
            f"{try_on_count:,} prepaid B2B try-on "
            f"credit{'s' if try_on_count != 1 else ''} are now available."
        )
    elif revenue_type == "B2B_CHECKOUT":
        description = "your Wearo business checkout"
        parts: list[str] = []
        if store_seat_count:
            parts.append(
                f"{store_seat_count:,} store seat{'s' if store_seat_count != 1 else ''} "
                "are active for this billing period"
            )
        if try_on_count:
            parts.append(
                f"{try_on_count:,} prepaid try-on "
                f"credit{'s' if try_on_count != 1 else ''} are now available"
            )
        entitlement = "; ".join(parts).capitalize() + "." if parts else "Your purchase is active."
    elif revenue_type == "SUBSCRIPTION":
        if order.get("billing_period_end") is not None:
            description = "your Wearo platform-fee invoice"
            entitlement = "Your platform-fee invoice has been paid."
        else:
            description = "your Wearo platform fee"
            entitlement = "Your Wearo business access is active for the next billing period."
    else:
        description = "your Wearo purchase"
        entitlement = "Your purchase is confirmed."

    return {
        "payment_description": description,
        "payment_amount": amount,
        "entitlement_summary": entitlement,
    }


class PostgresTopUps:
    def __init__(
        self,
        engine: Engine,
        gateway: PaymentGateway,
        webhook_secret: bytes,
        checkout_secret: bytes | None = None,
    ) -> None:
        self.engine = engine
        self.gateway = gateway
        self.webhook_secret = webhook_secret
        self.checkout_secret = checkout_secret if checkout_secret is not None else webhook_secret

    def packs(self, now: datetime | None = None) -> tuple[dict[str, object], ...]:
        current = now or datetime.now(UTC)
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """SELECT pack_id, code, purchased_tokens, promo_tokens, amount_minor,
                              currency, tax_rate_basis_points
                    FROM token_packs WHERE effective_from <= :now
                      AND (effective_until IS NULL OR effective_until > :now)
                    ORDER BY amount_minor, pack_id"""
                ),
                {"now": current},
            ).mappings()
            return tuple(dict(row) for row in rows)

    def run_postpaid_platform_billing(self, run_date: date) -> int:
        """Issue one GST-exclusive invoice for the preceding calendar month per business.

        The notification scheduler invokes this once daily.  Store fee periods keep the
        activation/deactivation price snapshot, so later pricing changes never rewrite
        an already completed month.
        """
        # The scheduler calls this daily so overdue invoices are enforced on
        # time.  New monthly invoices are issued only on the first day.
        if run_date.day != 1:
            self._mark_postpaid_invoices_overdue(
                datetime.combine(run_date, datetime.max.time(), UTC)
            )
            return 0
        period_end = datetime(run_date.year, run_date.month, 1, tzinfo=UTC)
        previous_month = (period_end - timedelta(days=1)).date()
        period_start = datetime(previous_month.year, previous_month.month, 1, tzinfo=UTC)
        next_month = (
            datetime(run_date.year + 1, 1, 1, tzinfo=UTC)
            if run_date.month == 12
            else datetime(run_date.year, run_date.month + 1, 1, tzinfo=UTC)
        )
        days_in_month = monthrange(previous_month.year, previous_month.month)[1]
        issued = 0
        with self.engine.connect() as connection:
            subscriptions = tuple(
                connection.execute(
                    text(
                        """SELECT subscription.tenant_id, subscription.account_id,
                                  profile.operating_profile
                           FROM business_subscriptions subscription
                           JOIN business_profiles profile
                             ON profile.tenant_id=subscription.tenant_id
                            AND profile.account_id=subscription.account_id
                           WHERE subscription.next_billing_at IS NOT NULL
                             AND subscription.next_billing_at <= :period_end
                             AND subscription.state NOT IN ('CANCELLED', 'EXPIRED')"""
                    ),
                    {"period_end": period_end},
                ).mappings()
            )
        for subscription in subscriptions:
            if self._issue_postpaid_platform_invoice(
                dict(subscription), period_start, period_end, next_month, days_in_month
            ):
                issued += 1
        self._mark_postpaid_invoices_overdue(datetime.combine(run_date, datetime.max.time(), UTC))
        return issued

    def _issue_postpaid_platform_invoice(
        self,
        subscription: dict[str, object],
        period_start: datetime,
        period_end: datetime,
        next_month: datetime,
        days_in_month: int,
    ) -> bool:
        now = datetime.now(UTC)
        tenant_id, account_id = subscription["tenant_id"], subscription["account_id"]
        with self.engine.begin() as connection:
            duplicate = connection.execute(
                text(
                    """SELECT 1 FROM payment_orders
                       WHERE tenant_id=:tenant AND revenue_type='SUBSCRIPTION'
                         AND billing_period_start=:start"""
                ),
                {"tenant": tenant_id, "start": period_start},
            ).scalar_one_or_none()
            if duplicate:
                return False
            periods = tuple(
                connection.execute(
                    text(
                        """SELECT store_fee_period_id, monthly_fee_minor, gst_basis_points,
                                  active_from, active_until
                           FROM business_store_fee_periods
                           WHERE tenant_id=:tenant AND account_id=:account
                             AND active_from < :period_end
                             AND (active_until IS NULL OR active_until > :period_start)"""
                    ),
                    {
                        "tenant": tenant_id,
                        "account": account_id,
                        "period_start": period_start,
                        "period_end": period_end,
                    },
                ).mappings()
            )
            lines: list[dict[str, int | str]] = []
            for fee_period in periods:
                active_from = max(fee_period["active_from"], period_start)
                active_until = min(fee_period["active_until"] or period_end, period_end)
                days = max((active_until.date() - active_from.date()).days, 1)
                subtotal = round(int(fee_period["monthly_fee_minor"]) * days / days_in_month)
                tax_rate = int(fee_period["gst_basis_points"])
                tax = round(subtotal * tax_rate / 10_000)
                lines.append(
                    {
                        "code": "STORE_PLATFORM_FEE",
                        "description": f"Platform fee for {days} active day(s)",
                        "quantity": days,
                        "unit_amount_minor": int(fee_period["monthly_fee_minor"]),
                        "subtotal_minor": subtotal,
                        "gst_basis_points": tax_rate,
                        "tax_minor": tax,
                        "amount_minor": subtotal + tax,
                    }
                )
            connection.execute(
                text(
                    """UPDATE business_subscriptions SET next_billing_at=:next, updated_at=:now
                       WHERE tenant_id=:tenant AND account_id=:account"""
                ),
                {"next": next_month, "now": now, "tenant": tenant_id, "account": account_id},
            )
            if not lines:
                return False
            pricing = (
                connection.execute(
                    text(
                        """SELECT pricing_id, payment_grace_days FROM platform_pricing_settings
                       WHERE business_type=:business_type AND effective_until IS NULL
                       ORDER BY effective_from DESC LIMIT 1"""
                    ),
                    {"business_type": subscription["operating_profile"]},
                )
                .mappings()
                .one_or_none()
            )
            # The line amounts are already locked in store fee periods.  An
            # active plan may have been retired since then; use its historic
            # id so the payment-order integrity rule is still satisfied.
            if pricing is None:
                pricing = (
                    connection.execute(
                        text(
                            """SELECT pricing_id, payment_grace_days
                           FROM platform_pricing_settings
                           WHERE business_type=:business_type
                           ORDER BY effective_from DESC LIMIT 1"""
                        ),
                        {"business_type": subscription["operating_profile"]},
                    )
                    .mappings()
                    .one_or_none()
                )
            if pricing is None:
                return False
            subtotal = sum(int(line["subtotal_minor"]) for line in lines)
            tax = sum(int(line["tax_minor"]) for line in lines)
            amount = subtotal + tax
            order_id, invoice_id = uuid4(), uuid4()
            gateway_order = self.gateway.create_order(
                order_id=order_id,
                amount_minor=amount,
                currency="INR",
                idempotency_key=f"b2b-platform:{tenant_id}:{period_start.date().isoformat()}",
            )
            due_at = now + timedelta(days=int(pricing["payment_grace_days"]))
            connection.execute(
                text(
                    """INSERT INTO payment_orders
                       (payment_order_id, account_id, tenant_id, platform_pricing_id,
                        provider_order_id, checkout_url, idempotency_key, amount_minor,
                        currency, purchased_tokens, promo_tokens, tax_rate_basis_points,
                        line_items, revenue_type, state, due_at, billing_period_start,
                        billing_period_end)
                       VALUES (:order, :account, :tenant, :pricing, :provider, :checkout, :key,
                               :amount, 'INR', 0, 0, 0, CAST(:lines AS jsonb), 'SUBSCRIPTION',
                               'PENDING', :due_at, :period_start, :period_end)"""
                ),
                {
                    "order": order_id,
                    "account": account_id,
                    "tenant": tenant_id,
                    "pricing": pricing["pricing_id"],
                    "provider": gateway_order.provider_order_id,
                    "checkout": gateway_order.checkout_url,
                    "key": f"b2b-platform:{tenant_id}:{period_start.date().isoformat()}",
                    "amount": amount,
                    "lines": json.dumps(lines),
                    "due_at": due_at,
                    "period_start": period_start,
                    "period_end": period_end,
                },
            )
            profile = (
                connection.execute(
                    text(
                        """SELECT legal_name, billing_email, billing_address,
                                  tax_identifier, jurisdiction
                       FROM business_profiles WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                )
                .mappings()
                .one()
            )
            connection.execute(
                text(
                    """INSERT INTO invoices
                       (invoice_id, account_id, tenant_id, payment_order_id, invoice_number,
                        issued_at, subtotal_minor, tax_minor, amount_minor, currency,
                        business_snapshot, tax_snapshot, line_items, document_url)
                       VALUES (:invoice, :account, :tenant, :order, :number, :now, :subtotal,
                               :tax, :amount, 'INR', CAST(:business AS jsonb),
                               CAST(:tax_snapshot AS jsonb), CAST(:lines AS jsonb), :url)"""
                ),
                {
                    "invoice": invoice_id,
                    "account": account_id,
                    "tenant": tenant_id,
                    "order": order_id,
                    "number": f"WINV-{now:%Y%m}-{invoice_id.hex[:12].upper()}",
                    "now": now,
                    "subtotal": subtotal,
                    "tax": tax,
                    "amount": amount,
                    "business": json.dumps(dict(profile)),
                    "tax_snapshot": json.dumps({"tax_exclusive": True, "tax_minor": tax}),
                    "lines": json.dumps(lines),
                    "url": f"/api/v1/business/tenants/{tenant_id}/invoices/{invoice_id}.txt",
                },
            )
        return True

    def _mark_postpaid_invoices_overdue(self, now: datetime) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """UPDATE business_subscriptions subscription
                       SET state='PAYMENT_DUE', updated_at=:now
                       WHERE subscription.state IN ('ACTIVE', 'TRIAL')
                         AND EXISTS (
                           SELECT 1 FROM payment_orders payment
                           WHERE payment.tenant_id=subscription.tenant_id
                             AND payment.account_id=subscription.account_id
                             AND payment.revenue_type='SUBSCRIPTION'
                             AND payment.state='PENDING' AND payment.due_at < :now
                         )"""
                ),
                {"now": now},
            )

    def purchase_context(self, principal_id: UUID, tenant_id: UUID) -> dict[str, object]:
        now = datetime.now(UTC)
        with self.engine.connect() as connection:
            try:
                account_id = require_tenant_scope(connection, principal_id, tenant_id).account_id
            except TenantScopeError:
                raise TopUpError("TOPUP_UNAVAILABLE", "Resource unavailable.") from None
            profile = cast(
                OperatingProfile,
                connection.execute(
                    text(
                        """SELECT operating_profile FROM business_profiles
                    WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                ).scalar_one(),
            )
            subscription = (
                connection.execute(
                    text(
                        """SELECT state, next_billing_at, platform_fee_payment_order_id
                    FROM business_subscriptions
                    WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                )
                .mappings()
                .one_or_none()
            )
            recommendation = RECOMMENDATIONS[profile]
            rates = {
                row["action_code"]: int(row["token_cost"])
                for row in connection.execute(
                    text(
                        """SELECT action_code, token_cost FROM price_versions
                        WHERE effective_from <= :now
                          AND (effective_until IS NULL OR effective_until > :now)"""
                    ),
                    {"now": now},
                ).mappings()
            }
            balance = int(
                connection.execute(
                    text(
                        """SELECT COALESCE(sum(amount), 0) FROM ledger_entries
                        WHERE account_id=:account"""
                    ),
                    {"account": account_id},
                ).scalar_one()
            )
        items = []
        for pack in self.packs_for_business(profile, now):
            purchased = pack["purchased_tokens"]
            promotional = pack["promo_tokens"]
            if not isinstance(purchased, int) or not isinstance(promotional, int):
                raise TopUpError("TOKEN_PACK_UNAVAILABLE", "Token pack is invalid.")
            tokens = purchased + promotional
            items.append(
                {
                    **pack,
                    "total_tokens": tokens,
                    "estimated_try_ons": estimate_try_ons(
                        tokens, recommendation.eligible_offerings, rates
                    ),
                }
            )
        return {
            "eligible": bool(recommendation.eligible_offerings),
            "platform_fee_paid": bool(
                subscription
                and subscription["state"] == "ACTIVE"
                and subscription["platform_fee_payment_order_id"]
                and subscription["next_billing_at"]
                and subscription["next_billing_at"] > now
            ),
            "subscription_state": subscription["state"] if subscription else "UNAVAILABLE",
            "eligible_offerings": recommendation.eligible_offerings,
            "current_token_balance": balance,
            "current_estimated_try_ons": estimate_try_ons(
                balance, recommendation.eligible_offerings, rates
            ),
            "items": tuple(items),
            "explanation": (
                "Estimates use current published per-action rates. Actual token costs vary by "
                "action and the rate shown before confirmation."
            ),
        }

    def packs_for_business(
        self, profile: OperatingProfile, now: datetime | None = None
    ) -> tuple[dict[str, object], ...]:
        current = now or datetime.now(UTC)
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    """SELECT pack_id, code, purchased_tokens, promo_tokens, amount_minor,
                              currency, tax_rate_basis_points, business_type
                    FROM token_packs WHERE effective_from <= :now
                      AND (effective_until IS NULL OR effective_until > :now)
                      AND (business_type IS NULL OR business_type=:business_type)
                    ORDER BY amount_minor, pack_id"""
                ),
                {"now": current, "business_type": profile},
            ).mappings()
            return tuple(dict(row) for row in rows)

    def platform_fee_context(self, principal_id: UUID, tenant_id: UUID) -> dict[str, object]:
        now = datetime.now(UTC)
        with self.engine.connect() as connection:
            try:
                account_id = require_tenant_scope(connection, principal_id, tenant_id).account_id
            except TenantScopeError:
                raise TopUpError("PLATFORM_FEE_UNAVAILABLE", "Resource unavailable.") from None
            subscription = (
                connection.execute(
                    text(
                        """SELECT plan_code, state, next_billing_at, platform_fee_payment_order_id,
                              store_seat_count, next_store_seat_count
                    FROM business_subscriptions
                    WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                )
                .mappings()
                .one_or_none()
            )
            profile = connection.execute(
                text(
                    """SELECT operating_profile FROM business_profiles
                    WHERE tenant_id=:tenant AND account_id=:account"""
                ),
                {"tenant": tenant_id, "account": account_id},
            ).scalar_one_or_none()
            if subscription is None or profile is None:
                raise TopUpError("PLATFORM_FEE_UNAVAILABLE", "Platform fee is unavailable.")
            price = (
                connection.execute(
                    text(
                        """SELECT pricing_id, plan_code, business_type, monthly_fee_minor,
                              try_on_token_cost, free_trial_tokens,
                              gst_basis_points
                    FROM platform_pricing_settings
                    WHERE business_type=:business_type
                      AND effective_from <= :now
                      AND (effective_until IS NULL OR effective_until > :now)
                    ORDER BY effective_from DESC LIMIT 1"""
                    ),
                    {
                        "business_type": profile,
                        "now": now,
                    },
                )
                .mappings()
                .one_or_none()
            )
            tryon_price = (
                connection.execute(
                    text(
                        """SELECT b2b_tryon_price_id, price_minor, try_on_token_cost,
                              gst_basis_points
                       FROM b2b_tryon_prices
                       WHERE business_type=:business_type AND effective_from <= :now
                         AND (effective_until IS NULL OR effective_until > :now)
                       ORDER BY effective_from DESC LIMIT 1"""
                    ),
                    {"business_type": profile, "now": now},
                )
                .mappings()
                .one_or_none()
            )
            active_store_count = connection.execute(
                text(
                    """SELECT count(*) FROM business_stores
                       WHERE tenant_id=:tenant AND account_id=:account AND status='ACTIVE'"""
                ),
                {"tenant": tenant_id, "account": account_id},
            ).scalar_one()
            pending_invoice = (
                connection.execute(
                    text(
                        """SELECT payment_order_id, amount_minor, currency, due_at, checkout_url,
                              provider_order_id,
                              billing_period_start, billing_period_end
                       FROM payment_orders
                       WHERE tenant_id=:tenant AND account_id=:account
                         AND revenue_type='SUBSCRIPTION' AND state='PENDING'
                       ORDER BY billing_period_end DESC NULLS LAST LIMIT 1"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                )
                .mappings()
                .one_or_none()
            )
        paid = bool(
            subscription["state"] == "ACTIVE"
            and subscription["platform_fee_payment_order_id"]
            and subscription["next_billing_at"]
            and subscription["next_billing_at"] > now
        )
        if price is None:
            return {
                "available": False,
                "paid": paid,
                "plan_code": subscription["plan_code"],
                "subscription_state": subscription["state"],
                "next_billing_at": subscription["next_billing_at"],
                "message": "A platform fee has not yet been published for this business type and "
                "plan.",
                "active_store_count": active_store_count,
                "pending_platform_invoice": dict(pending_invoice) if pending_invoice else None,
            }
        return {
            "available": True,
            "paid": paid,
            "plan_code": subscription["plan_code"],
            "subscription_state": subscription["state"],
            "next_billing_at": subscription["next_billing_at"],
            "pricing_id": price["pricing_id"],
            "business_type": price["business_type"],
            "store_fee_minor": price["monthly_fee_minor"],
            "try_on_price_minor": tryon_price["price_minor"] if tryon_price else None,
            "try_on_gst_basis_points": (tryon_price["gst_basis_points"] if tryon_price else None),
            "try_on_available": tryon_price is not None,
            "store_seat_count": subscription["store_seat_count"],
            "next_store_seat_count": subscription["next_store_seat_count"],
            "active_store_count": active_store_count,
            "pending_platform_invoice": dict(pending_invoice) if pending_invoice else None,
            "payment_key_id": self.gateway.key_id,
            "onboarding_bonus_try_ons": int(price["free_trial_tokens"])
            // max(int(price["try_on_token_cost"]), 1),
            "currency": "INR",
            "gst_basis_points": price["gst_basis_points"],
            "tax_exclusive": True,
        }

    def create_b2b_tryon_order(
        self, principal_id: UUID, tenant_id: UUID, try_on_count: int, idempotency_key: str
    ) -> dict[str, object]:
        key = idempotency_key.strip()
        if not 8 <= len(key) <= 100 or try_on_count < 1:
            raise TopUpError("INVALID_B2B_TRYON_PURCHASE", "Choose one or more try-ons.")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            try:
                account_id = require_tenant_scope(
                    connection, principal_id, tenant_id, roles=frozenset({"OWNER"})
                ).account_id
            except TenantScopeError:
                raise TopUpError("TOPUP_UNAVAILABLE", "Resource unavailable.") from None
            subscription = (
                connection.execute(
                    text(
                        """SELECT subscription.state, profile.operating_profile
                       FROM business_subscriptions subscription
                       JOIN business_profiles profile
                         ON profile.tenant_id=subscription.tenant_id
                        AND profile.account_id=subscription.account_id
                       WHERE subscription.tenant_id=:tenant AND subscription.account_id=:account
                       FOR UPDATE OF subscription"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                )
                .mappings()
                .one_or_none()
            )
            if subscription is None or subscription["state"] not in {"ACTIVE", "TRIAL"}:
                raise TopUpError(
                    "PLATFORM_FEE_PAYMENT_REQUIRED",
                    "Resolve platform billing before buying try-ons.",
                )
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"b2b-tryon:{account_id}:{key}"},
            )
            existing = (
                connection.execute(
                    text(
                        """SELECT payment_order_id, provider_order_id, checkout_url, state,
                              amount_minor, currency
                       FROM payment_orders WHERE account_id=:account AND idempotency_key=:key"""
                    ),
                    {"account": account_id, "key": key},
                )
                .mappings()
                .one_or_none()
            )
            if existing:
                return {**dict(existing), "key_id": self.gateway.key_id}
            price = (
                connection.execute(
                    text(
                        """SELECT b2b_tryon_price_id, price_minor, try_on_token_cost,
                              gst_basis_points
                       FROM b2b_tryon_prices
                       WHERE business_type=:business_type AND effective_from <= :now
                         AND (effective_until IS NULL OR effective_until > :now)
                       ORDER BY effective_from DESC LIMIT 1"""
                    ),
                    {"business_type": subscription["operating_profile"], "now": now},
                )
                .mappings()
                .one_or_none()
            )
            if price is None:
                raise TopUpError(
                    "B2B_TRYON_PRICE_UNAVAILABLE",
                    "A prepaid try-on price is not published for this business type.",
                )
            subtotal = try_on_count * int(price["price_minor"])
            tax = round(subtotal * int(price["gst_basis_points"]) / 10_000)
            amount = subtotal + tax
            order_id = uuid4()
            gateway_order = self.gateway.create_order(
                order_id=order_id, amount_minor=amount, currency="INR", idempotency_key=key
            )
            line_items = [
                {
                    "code": "TRY_ON_CREDITS",
                    "description": "Prepaid B2B try-on credits",
                    "quantity": try_on_count,
                    "unit_amount_minor": int(price["price_minor"]),
                    "subtotal_minor": subtotal,
                    "gst_basis_points": int(price["gst_basis_points"]),
                    "tax_minor": tax,
                    "amount_minor": amount,
                }
            ]
            connection.execute(
                text(
                    """INSERT INTO payment_orders
                    (payment_order_id, account_id, tenant_id, provider_order_id, checkout_url,
                     idempotency_key, amount_minor, currency, purchased_tokens, promo_tokens,
                     tax_rate_basis_points, try_on_count, line_items, revenue_type, state)
                    VALUES (:order, :account, :tenant, :provider, :checkout, :key, :amount,
                            'INR', :tokens, 0, :gst, :try_ons, CAST(:lines AS jsonb),
                            'B2B_TRYON_CREDITS', 'PENDING')"""
                ),
                {
                    "order": order_id,
                    "account": account_id,
                    "tenant": tenant_id,
                    "provider": gateway_order.provider_order_id,
                    "checkout": gateway_order.checkout_url,
                    "key": key,
                    "amount": amount,
                    "tokens": try_on_count * int(price["try_on_token_cost"]),
                    "gst": int(price["gst_basis_points"]),
                    "try_ons": try_on_count,
                    "lines": json.dumps(line_items),
                },
            )
        return {
            "payment_order_id": order_id,
            "provider_order_id": gateway_order.provider_order_id,
            "checkout_url": gateway_order.checkout_url,
            "key_id": gateway_order.key_id,
            "state": "PENDING",
            "amount_minor": amount,
            "currency": "INR",
        }

    def plans_context(self, principal_id: UUID, tenant_id: UUID) -> dict[str, object]:
        now = datetime.now(UTC)
        with self.engine.connect() as connection:
            try:
                account_id = require_tenant_scope(connection, principal_id, tenant_id).account_id
            except TenantScopeError:
                raise TopUpError("BUSINESS_PLANS_UNAVAILABLE", "Resource unavailable.") from None
            profile = connection.execute(
                text(
                    """SELECT operating_profile FROM business_profiles
                    WHERE tenant_id=:tenant AND account_id=:account"""
                ),
                {"tenant": tenant_id, "account": account_id},
            ).scalar_one_or_none()
            if profile is None:
                raise TopUpError("BUSINESS_PLANS_UNAVAILABLE", "Published plans are unavailable.")
            rows = connection.execute(
                text(
                    """SELECT plan_code, business_type, monthly_fee_minor, try_on_price_minor,
                              try_on_token_cost,
                              free_trial_tokens, trial_duration_days, payment_grace_days,
                              gst_basis_points
                    FROM platform_pricing_settings
                    WHERE business_type=:business_type
                      AND effective_from <= :now
                      AND (effective_until IS NULL OR effective_until > :now)
                    ORDER BY effective_from DESC LIMIT 1"""
                ),
                {"business_type": profile, "now": now},
            ).mappings()
            items = []
            for row in rows:
                item = {**dict(row), "currency": "INR"}
                item["free_trial_try_ons"] = int(item["free_trial_tokens"]) // max(
                    int(item["try_on_token_cost"]), 1
                )
                items.append(item)
            return {"business_type": profile, "items": items}

    def create_platform_fee_order(
        self,
        principal_id: UUID,
        tenant_id: UUID,
        store_seat_count: int,
        try_on_count: int,
        idempotency_key: str,
    ) -> dict[str, object]:
        key = idempotency_key.strip()
        if not 8 <= len(key) <= 100:
            raise TopUpError("INVALID_IDEMPOTENCY_KEY", "A valid idempotency key is required.")
        if store_seat_count < 1 or try_on_count < 0:
            raise TopUpError(
                "INVALID_B2B_CHECKOUT", "Choose at least one store and a valid try-on count."
            )
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            try:
                account_id = require_tenant_scope(
                    connection, principal_id, tenant_id, roles=frozenset({"OWNER"})
                ).account_id
            except TenantScopeError:
                raise TopUpError("PLATFORM_FEE_UNAVAILABLE", "Resource unavailable.") from None
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"platform-fee:{account_id}:{key}"},
            )
            existing = (
                connection.execute(
                    text(
                        """SELECT payment_order_id, provider_order_id, checkout_url, state,
                              amount_minor, currency
                    FROM payment_orders WHERE account_id=:account AND idempotency_key=:key"""
                    ),
                    {"account": account_id, "key": key},
                )
                .mappings()
                .one_or_none()
            )
            if existing:
                return {**dict(existing), "key_id": self.gateway.key_id}
            row = (
                connection.execute(
                    text(
                        """SELECT subscription.plan_code, subscription.state,
                              subscription.next_billing_at,
                              subscription.platform_fee_payment_order_id,
                              subscription.store_seat_count, subscription.next_store_seat_count,
                              profile.operating_profile
                    FROM business_subscriptions subscription
                    JOIN business_profiles profile
                      ON profile.tenant_id=subscription.tenant_id
                     AND profile.account_id=subscription.account_id
                    WHERE subscription.tenant_id=:tenant AND subscription.account_id=:account
                    FOR UPDATE OF subscription"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise TopUpError("PLATFORM_FEE_UNAVAILABLE", "Platform fee is unavailable.")
            price = (
                connection.execute(
                    text(
                        """SELECT pricing_id, plan_code, monthly_fee_minor, try_on_price_minor,
                              try_on_token_cost, free_trial_tokens, gst_basis_points
                    FROM platform_pricing_settings
                    WHERE business_type=:business_type
                      AND effective_from <= :now
                      AND (effective_until IS NULL OR effective_until > :now)
                    ORDER BY effective_from DESC LIMIT 1"""
                    ),
                    {"business_type": row["operating_profile"], "now": now},
                )
                .mappings()
                .one_or_none()
            )
            if price is None:
                raise TopUpError(
                    "PLATFORM_FEE_UNAVAILABLE",
                    "No platform fee is published for this business type and plan.",
                )
            current_seats = int(row["store_seat_count"] or 0)
            onboarding_bonus_tokens = (
                int(price["free_trial_tokens"]) if not row["platform_fee_payment_order_id"] else 0
            )
            renewal_due = (
                row["state"] != "ACTIVE"
                or not row["platform_fee_payment_order_id"]
                or not row["next_billing_at"]
                or row["next_billing_at"] <= now
            )
            if not renewal_due and store_seat_count != current_seats:
                raise TopUpError(
                    "STORE_SEATS_CHANGE_AT_RENEWAL",
                    "Store-seat changes take effect at renewal. Schedule the next store count "
                    "first.",
                )
            if renewal_due:
                pending_seats = row["next_store_seat_count"]
                if pending_seats is not None and store_seat_count != int(pending_seats):
                    raise TopUpError(
                        "STORE_SEATS_SCHEDULED",
                        "Use the store-seat count already scheduled for this renewal.",
                    )
                active_stores = int(
                    connection.execute(
                        text(
                            """SELECT count(*) FROM business_stores
                            WHERE tenant_id=:tenant AND account_id=:account AND status='ACTIVE'"""
                        ),
                        {"tenant": tenant_id, "account": account_id},
                    ).scalar_one()
                )
                if active_stores > store_seat_count:
                    raise TopUpError(
                        "ACTIVE_STORE_SEATS_EXCEEDED",
                        "Disable stores until the active store count fits the selected store "
                        "seats.",
                    )
            rate = int(price["gst_basis_points"])
            lines: list[dict[str, int | str]] = []
            if renewal_due:
                store_subtotal = store_seat_count * int(price["monthly_fee_minor"])
                store_tax = round(store_subtotal * rate / 10_000)
                lines.append(
                    {
                        "code": "STORE_SEATS",
                        "description": "Monthly platform fee per active store seat",
                        "quantity": store_seat_count,
                        "unit_amount_minor": int(price["monthly_fee_minor"]),
                        "subtotal_minor": store_subtotal,
                        "gst_basis_points": rate,
                        "tax_minor": store_tax,
                        "amount_minor": store_subtotal + store_tax,
                    }
                )
            if try_on_count:
                try_on_subtotal = try_on_count * int(price["try_on_price_minor"])
                try_on_tax = round(try_on_subtotal * rate / 10_000)
                lines.append(
                    {
                        "code": "TRY_ON_CREDITS",
                        "description": "Prepaid try-on credits",
                        "quantity": try_on_count,
                        "unit_amount_minor": int(price["try_on_price_minor"]),
                        "subtotal_minor": try_on_subtotal,
                        "gst_basis_points": rate,
                        "tax_minor": try_on_tax,
                        "amount_minor": try_on_subtotal + try_on_tax,
                    }
                )
            if onboarding_bonus_tokens:
                bonus_try_ons = onboarding_bonus_tokens // max(int(price["try_on_token_cost"]), 1)
                lines.append(
                    {
                        "code": "ONBOARDING_BONUS",
                        "description": "One-time onboarding try-on bonus",
                        "quantity": bonus_try_ons,
                        "unit_amount_minor": 0,
                        "subtotal_minor": 0,
                        "gst_basis_points": 0,
                        "tax_minor": 0,
                        "amount_minor": 0,
                    }
                )
            subtotal = sum(int(line["subtotal_minor"]) for line in lines)
            tax = sum(int(line["tax_minor"]) for line in lines)
            amount = subtotal + tax
            if amount <= 0:
                raise TopUpError(
                    "INVALID_B2B_CHECKOUT", "Choose store seats or try-ons to continue."
                )
            purchased_tokens = try_on_count * int(price["try_on_token_cost"])
            order_id = uuid4()
            gateway_order = self.gateway.create_order(
                order_id=order_id,
                amount_minor=amount,
                currency="INR",
                idempotency_key=key,
            )
            connection.execute(
                text(
                    """INSERT INTO payment_orders
                    (payment_order_id, account_id, tenant_id, platform_pricing_id,
                     provider_order_id, checkout_url, idempotency_key, amount_minor,
                     currency, purchased_tokens, promo_tokens, tax_rate_basis_points,
                     store_seat_count, try_on_count, line_items, revenue_type, state)
                    VALUES (:order, :account, :tenant, :pricing, :provider, :checkout, :key,
                            :amount, :currency, :purchased_tokens, :promo_tokens, :tax_rate,
                            :store_seats, :try_on_count, CAST(:line_items AS jsonb),
                            'B2B_CHECKOUT', 'PENDING')"""
                ),
                {
                    "order": order_id,
                    "account": account_id,
                    "tenant": tenant_id,
                    "pricing": price["pricing_id"],
                    "provider": gateway_order.provider_order_id,
                    "checkout": gateway_order.checkout_url,
                    "key": key,
                    "amount": amount,
                    "currency": "INR",
                    "purchased_tokens": purchased_tokens,
                    "promo_tokens": onboarding_bonus_tokens,
                    "tax_rate": rate,
                    "store_seats": store_seat_count,
                    "try_on_count": try_on_count,
                    "line_items": json.dumps(lines),
                },
            )
        return {
            "payment_order_id": order_id,
            "provider_order_id": gateway_order.provider_order_id,
            "checkout_url": gateway_order.checkout_url,
            "key_id": gateway_order.key_id,
            "state": "PENDING",
            "amount_minor": amount,
            "currency": "INR",
        }

    def schedule_store_seats(
        self, principal_id: UUID, tenant_id: UUID, next_store_seat_count: int
    ) -> dict[str, object]:
        with self.engine.begin() as connection:
            try:
                account_id = require_tenant_scope(
                    connection, principal_id, tenant_id, roles=frozenset({"OWNER"})
                ).account_id
            except TenantScopeError:
                raise TopUpError("PLATFORM_FEE_UNAVAILABLE", "Resource unavailable.") from None
            row = (
                connection.execute(
                    text(
                        """UPDATE business_subscriptions
                    SET next_store_seat_count=:seats, updated_at=:now
                    WHERE tenant_id=:tenant AND account_id=:account
                    RETURNING store_seat_count, next_store_seat_count, next_billing_at"""
                    ),
                    {
                        "seats": next_store_seat_count,
                        "now": datetime.now(UTC),
                        "tenant": tenant_id,
                        "account": account_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise TopUpError("PLATFORM_FEE_UNAVAILABLE", "Platform fee is unavailable.")
        return {**dict(row), "effective": "NEXT_RENEWAL"}

    def create_order(
        self, principal_id: UUID, tenant_id: UUID, pack_id: UUID, idempotency_key: str
    ) -> dict[str, object]:
        key = idempotency_key.strip()
        if not 8 <= len(key) <= 100:
            raise TopUpError("INVALID_IDEMPOTENCY_KEY", "A valid idempotency key is required.")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            try:
                account_id = require_tenant_scope(
                    connection, principal_id, tenant_id, roles=frozenset({"OWNER"})
                ).account_id
            except TenantScopeError:
                raise TopUpError("TOPUP_UNAVAILABLE", "Resource unavailable.") from None
            profile = cast(
                OperatingProfile,
                connection.execute(
                    text(
                        """SELECT operating_profile FROM business_profiles
                    WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                ).scalar_one(),
            )
            subscription = (
                connection.execute(
                    text(
                        """SELECT state, next_billing_at, platform_fee_payment_order_id
                    FROM business_subscriptions
                    WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {"tenant": tenant_id, "account": account_id},
                )
                .mappings()
                .one_or_none()
            )
            if (
                subscription is None
                or subscription["state"] != "ACTIVE"
                or not subscription["platform_fee_payment_order_id"]
                or not subscription["next_billing_at"]
                or subscription["next_billing_at"] <= now
            ):
                raise TopUpError(
                    "PLATFORM_FEE_PAYMENT_REQUIRED",
                    "Pay the prepaid platform fee before purchasing Wearo Tokens.",
                )
            if not RECOMMENDATIONS[profile].eligible_offerings:
                raise TopUpError(
                    "TOPUP_NOT_ELIGIBLE", "This operating profile has no eligible offering."
                )
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"topup:{account_id}:{key}"},
            )
            existing = (
                connection.execute(
                    text(
                        """SELECT payment_order_id, provider_order_id, checkout_url, state,
                              amount_minor, currency
                    FROM payment_orders WHERE account_id = :account AND idempotency_key = :key"""
                    ),
                    {"account": account_id, "key": key},
                )
                .mappings()
                .one_or_none()
            )
            if existing:
                return {**dict(existing), "key_id": self.gateway.key_id}
            pack = (
                connection.execute(
                    text(
                        """SELECT purchased_tokens, promo_tokens, amount_minor, currency,
                              tax_rate_basis_points
                    FROM token_packs WHERE pack_id = :pack AND effective_from <= :now
                      AND (effective_until IS NULL OR effective_until > :now)
                      AND (business_type IS NULL OR business_type=:business_type)"""
                    ),
                    {"pack": pack_id, "now": now, "business_type": profile},
                )
                .mappings()
                .one_or_none()
            )
            if pack is None:
                raise TopUpError("TOKEN_PACK_UNAVAILABLE", "Token pack is unavailable.")
            order_id = uuid4()
            gateway_order = self.gateway.create_order(
                order_id=order_id,
                amount_minor=pack["amount_minor"],
                currency=pack["currency"],
                idempotency_key=key,
            )
            connection.execute(
                text(
                    """INSERT INTO payment_orders
                    (payment_order_id, account_id, tenant_id, pack_id, provider_order_id,
                     checkout_url, idempotency_key, amount_minor, currency, purchased_tokens,
                     promo_tokens, tax_rate_basis_points, state)
                    VALUES (:order, :account, :tenant, :pack, :provider, :checkout, :key,
                            :amount, :currency, :purchased, :promo, :tax_rate, 'PENDING')"""
                ),
                {
                    "order": order_id,
                    "account": account_id,
                    "tenant": tenant_id,
                    "pack": pack_id,
                    "provider": gateway_order.provider_order_id,
                    "checkout": gateway_order.checkout_url,
                    "key": key,
                    "amount": pack["amount_minor"],
                    "currency": pack["currency"],
                    "purchased": pack["purchased_tokens"],
                    "promo": pack["promo_tokens"],
                    "tax_rate": pack["tax_rate_basis_points"],
                },
            )
        return {
            "payment_order_id": order_id,
            "provider_order_id": gateway_order.provider_order_id,
            "checkout_url": gateway_order.checkout_url,
            "key_id": gateway_order.key_id,
            "state": "PENDING",
            "amount_minor": pack["amount_minor"],
            "currency": pack["currency"],
        }

    def create_consumer_order(
        self, account_id: UUID, package_id: UUID, idempotency_key: str
    ) -> dict[str, object]:
        key = idempotency_key.strip()
        if not 8 <= len(key) <= 100:
            raise TopUpError("INVALID_IDEMPOTENCY_KEY", "A valid idempotency key is required.")
        with self.engine.begin() as connection:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"consumer-topup:{account_id}:{key}"},
            )
            existing = (
                connection.execute(
                    text(
                        """SELECT payment_order_id, provider_order_id, checkout_url, state,
                              amount_minor, currency
                       FROM payment_orders
                       WHERE account_id=:account AND idempotency_key=:key"""
                    ),
                    {"account": account_id, "key": key},
                )
                .mappings()
                .one_or_none()
            )
            if existing:
                return {**dict(existing), "key_id": self.gateway.key_id}
            package = (
                connection.execute(
                    text(
                        """SELECT p.retail_package_id, p.minimum_amount_minor,
                              p.gst_basis_points, p.currency, r.tokens_per_tryon
                       FROM retail_tryon_packages p
                       JOIN retail_tryon_prices r ON r.effective_until IS NULL
                                                AND r.effective_from <= now()
                       WHERE p.retail_package_id=:package AND p.active=true
                       ORDER BY r.effective_from DESC LIMIT 1"""
                    ),
                    {"package": package_id},
                )
                .mappings()
                .one_or_none()
            )
            if package is None:
                raise TopUpError("TOKEN_PACK_UNAVAILABLE", "Try-on package is unavailable.")
            base_amount = int(package["minimum_amount_minor"])
            gst_rate = int(package["gst_basis_points"])
            amount_minor = base_amount + round(base_amount * gst_rate / 10_000)
            purchased_tokens = base_amount // 20
            order_id = uuid4()
            gateway_order = self.gateway.create_order(
                order_id=order_id,
                amount_minor=amount_minor,
                currency=str(package["currency"]),
                idempotency_key=key,
            )
            connection.execute(
                text(
                    """INSERT INTO payment_orders
                       (payment_order_id, account_id, retail_package_id, provider_order_id,
                        checkout_url, idempotency_key, amount_minor, currency,
                        purchased_tokens, promo_tokens, tax_rate_basis_points, state)
                       VALUES (:order, :account, :package, :provider, :checkout, :key,
                               :amount, :currency, :tokens, 0, :tax_rate, 'PENDING')"""
                ),
                {
                    "order": order_id,
                    "account": account_id,
                    "package": package_id,
                    "provider": gateway_order.provider_order_id,
                    "checkout": gateway_order.checkout_url,
                    "key": key,
                    "amount": amount_minor,
                    "currency": package["currency"],
                    "tokens": purchased_tokens,
                    "tax_rate": gst_rate,
                },
            )
        return {
            "payment_order_id": order_id,
            "provider_order_id": gateway_order.provider_order_id,
            "key_id": gateway_order.key_id,
            "state": "PENDING",
            "amount_minor": amount_minor,
            "currency": package["currency"],
        }

    def verify_checkout_payment(
        self,
        principal_id: UUID,
        tenant_id: UUID,
        provider_order_id: str,
        provider_payment_id: str,
        signature: str,
    ) -> dict[str, object]:
        with self.engine.connect() as connection:
            try:
                account_id = require_tenant_scope(connection, principal_id, tenant_id).account_id
            except TenantScopeError:
                raise TopUpError(
                    "PAYMENT_ORDER_UNAVAILABLE", "Payment order is unavailable."
                ) from None
            exists = connection.execute(
                text(
                    """SELECT 1 FROM payment_orders
                    WHERE account_id=:account AND tenant_id=:tenant
                      AND provider_order_id=:provider"""
                ),
                {"account": account_id, "tenant": tenant_id, "provider": provider_order_id},
            ).scalar_one_or_none()
        if not exists:
            raise TopUpError("PAYMENT_ORDER_UNAVAILABLE", "Payment order is unavailable.")
        return self._confirm_checkout_payment(provider_order_id, provider_payment_id, signature)

    def verify_consumer_checkout_payment(
        self,
        account_id: UUID,
        provider_order_id: str,
        provider_payment_id: str,
        signature: str,
    ) -> dict[str, object]:
        with self.engine.connect() as connection:
            exists = connection.execute(
                text(
                    """SELECT 1 FROM payment_orders
                       WHERE account_id=:account AND tenant_id IS NULL
                         AND provider_order_id=:provider"""
                ),
                {"account": account_id, "provider": provider_order_id},
            ).scalar_one_or_none()
        if not exists:
            raise TopUpError("PAYMENT_ORDER_UNAVAILABLE", "Payment order is unavailable.")
        return self._confirm_checkout_payment(provider_order_id, provider_payment_id, signature)

    def _confirm_checkout_payment(
        self, provider_order_id: str, provider_payment_id: str, signature: str
    ) -> dict[str, object]:
        verify_payment_signature(
            provider_order_id, provider_payment_id, signature, self.checkout_secret
        )
        fetch_payment = getattr(self.gateway, "fetch_payment", None)
        if not callable(fetch_payment):
            raise TopUpError("PAYMENT_GATEWAY_UNAVAILABLE", "Payment verification is unavailable.")
        payment = fetch_payment(provider_payment_id)
        with self.engine.connect() as connection:
            order = (
                connection.execute(
                    text(
                        """SELECT amount_minor, currency FROM payment_orders
                       WHERE provider_order_id=:provider"""
                    ),
                    {"provider": provider_order_id},
                )
                .mappings()
                .one_or_none()
            )
        if order is None:
            raise TopUpError("PAYMENT_ORDER_UNAVAILABLE", "Payment order is unavailable.")
        try:
            payment_amount = int(payment.get("amount", -1))
        except (TypeError, ValueError):
            payment_amount = -1
        if (
            str(payment.get("order_id", "")) != provider_order_id
            or str(payment.get("id", "")) != provider_payment_id
            or payment_amount != int(order["amount_minor"])
            or str(payment.get("currency", "")).upper() != str(order["currency"]).upper()
        ):
            raise TopUpError("PAYMENT_DETAILS_MISMATCH", "Payment details do not match the order.")
        if payment.get("captured") is not True and payment.get("status") != "captured":
            return {"success": True, "pending": True, "credited": False}
        result = self._accept_verified_event(
            event_id=f"checkout:{provider_payment_id}",
            provider_order_id=provider_order_id,
            status="CONFIRMED",
            provider_payment_id=provider_payment_id,
        )
        return {"success": True, **result}

    def accept_webhook(
        self, payload: bytes, signature: str | None, event_id_header: str | None = None
    ) -> dict[str, object]:
        verify_webhook_signature(payload, signature, self.webhook_secret)
        try:
            event = json.loads(payload)
            event_name = str(event["event"])
            payment = event.get("payload", {}).get("payment", {}).get("entity", {})
            refund = event.get("payload", {}).get("refund", {}).get("entity", {})
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            raise TopUpError("INVALID_PAYMENT_EVENT", "Payment event is invalid.") from None
        mapping = {
            "payment.captured": "CONFIRMED",
            "order.paid": "CONFIRMED",
            "payment.failed": "FAILED",
            "refund.processed": "REFUNDED",
        }
        status = mapping.get(event_name)
        if status is None:
            return {"accepted": True, "ignored": True}
        provider_order_id = str(payment.get("order_id", ""))
        provider_payment_id = str(payment.get("id", refund.get("payment_id", "")))
        payment_amount = payment.get("amount")
        payment_currency = str(payment.get("currency", ""))
        provider_refund_id = str(refund.get("id", ""))
        refund_amount = refund.get("amount")
        if not provider_order_id or not provider_payment_id:
            raise TopUpError("INVALID_PAYMENT_EVENT", "Payment identifiers are required.")
        if status == "CONFIRMED" and (not isinstance(payment_amount, int) or not payment_currency):
            raise TopUpError("INVALID_PAYMENT_EVENT", "Payment amount and currency are required.")
        if status == "REFUNDED" and (not provider_refund_id or not isinstance(refund_amount, int)):
            raise TopUpError("INVALID_PAYMENT_EVENT", "Refund details are required.")
        event_id = event_id_header or f"{event_name}:{provider_refund_id or provider_payment_id}"
        return self._accept_verified_event(
            event_id=event_id,
            provider_order_id=provider_order_id,
            status=status,
            provider_payment_id=provider_payment_id,
            provider_refund_id=provider_refund_id,
            refund_amount=refund_amount if isinstance(refund_amount, int) else None,
            payment_amount=payment_amount if isinstance(payment_amount, int) else None,
            payment_currency=payment_currency,
        )

    def _accept_verified_event(
        self,
        *,
        event_id: str,
        provider_order_id: str,
        status: str,
        provider_payment_id: str,
        provider_refund_id: str = "",
        refund_amount: int | None = None,
        payment_amount: int | None = None,
        payment_currency: str = "",
    ) -> dict[str, object]:
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"payment-event:{event_id}"},
            )
            duplicate = connection.execute(
                text("SELECT payment_event_id FROM payment_events WHERE provider_event_id=:event"),
                {"event": event_id},
            ).scalar_one_or_none()
            if duplicate:
                return {"accepted": True, "duplicate": True}
            order = (
                connection.execute(
                    text(
                        """SELECT * FROM payment_orders
                        WHERE provider_order_id=:provider FOR UPDATE"""
                    ),
                    {"provider": provider_order_id},
                )
                .mappings()
                .one_or_none()
            )
            if order is None:
                raise TopUpError("PAYMENT_ORDER_UNAVAILABLE", "Payment order is unavailable.")
            if status == "CONFIRMED" and (
                payment_amount is not None
                and (
                    payment_amount != int(order["amount_minor"])
                    or payment_currency.upper() != str(order["currency"]).upper()
                )
            ):
                raise TopUpError(
                    "PAYMENT_DETAILS_MISMATCH", "Payment details do not match the order."
                )
            connection.execute(
                text(
                    """INSERT INTO payment_events
                    (account_id, payment_order_id, provider_event_id, event_type, received_at)
                    VALUES (:account, :order, :event, :type, :now)"""
                ),
                {
                    "account": order["account_id"],
                    "order": order["payment_order_id"],
                    "event": event_id,
                    "type": status,
                    "now": now,
                },
            )
            if status == "FAILED":
                if order["state"] != "CONFIRMED":
                    connection.execute(
                        text(
                            """UPDATE payment_orders SET state='FAILED', updated_at=:now
                            WHERE payment_order_id=:order"""
                        ),
                        {"now": now, "order": order["payment_order_id"]},
                    )
                return {"accepted": True, "credited": False}
            if status == "REFUNDED":
                return self._apply_refund(
                    connection,
                    order=dict(order),
                    provider_refund_id=provider_refund_id,
                    amount_minor=refund_amount,
                    now=now,
                )
            if order["state"] == "CONFIRMED":
                return {"accepted": True, "credited": False}
            wallet_id: UUID = connection.execute(
                text(
                    """INSERT INTO wallets (account_id) VALUES (:account)
                    ON CONFLICT (account_id) DO UPDATE SET account_id=EXCLUDED.account_id
                    RETURNING wallet_id"""
                ),
                {"account": order["account_id"]},
            ).scalar_one()
            total = 0
            for bucket_type, amount in (
                ("PURCHASED", order["purchased_tokens"]),
                ("PROMO", order["promo_tokens"]),
            ):
                if not amount:
                    continue
                bucket_id: UUID | None = None
                if bucket_type == "PURCHASED":
                    bucket_id = connection.execute(
                        text(
                            """SELECT bucket_id FROM wallet_buckets
                            WHERE wallet_id=:wallet AND bucket_type='PURCHASED' FOR UPDATE"""
                        ),
                        {"wallet": wallet_id},
                    ).scalar_one_or_none()
                if bucket_id is None:
                    bucket_id = connection.execute(
                        text(
                            """INSERT INTO wallet_buckets (account_id, wallet_id, bucket_type)
                            VALUES (:account, :wallet, :type) RETURNING bucket_id"""
                        ),
                        {"account": order["account_id"], "wallet": wallet_id, "type": bucket_type},
                    ).scalar_one()
                connection.execute(
                    text(
                        """INSERT INTO ledger_entries
                        (account_id, tenant_id, wallet_id, bucket_id,
                         entry_type, amount, operation_key)
                        VALUES (:account, :tenant, :wallet, :bucket, 'CREDIT', :amount, :key)"""
                    ),
                    {
                        "account": order["account_id"],
                        "tenant": order["tenant_id"],
                        "wallet": wallet_id,
                        "bucket": bucket_id,
                        "amount": amount,
                        "key": f"topup:{order['payment_order_id']}:{bucket_type}",
                    },
                )
                total += int(amount)
            receipt_id = uuid4()
            connection.execute(
                text(
                    """INSERT INTO payment_receipts
                    (receipt_id, account_id, payment_order_id, receipt_number,
                     provider_payment_id, amount_minor, currency, tokens_credited, issued_at)
                    VALUES (:receipt, :account, :order, :number, :payment, :amount,
                            :currency, :tokens, :now)"""
                ),
                {
                    "receipt": receipt_id,
                    "account": order["account_id"],
                    "order": order["payment_order_id"],
                    "number": f"WRC-{receipt_id.hex[:16].upper()}",
                    "payment": provider_payment_id,
                    "amount": order["amount_minor"],
                    "currency": order["currency"],
                    "tokens": total,
                    "now": now,
                },
            )
            if order["tenant_id"] is not None:
                profile = (
                    connection.execute(
                        text(
                            """SELECT legal_name, billing_email, billing_address, tax_identifier,
                                  jurisdiction
                            FROM business_profiles
                            WHERE tenant_id=:tenant AND account_id=:account"""
                        ),
                        {"tenant": order["tenant_id"], "account": order["account_id"]},
                    )
                    .mappings()
                    .one()
                )
                line_items = order.get("line_items")
                tax_exclusive_b2b = order["revenue_type"] in {
                    "B2B_CHECKOUT",
                    "B2B_TRYON_CREDITS",
                    "SUBSCRIPTION",
                }
                if tax_exclusive_b2b and isinstance(line_items, list):
                    subtotal_minor = sum(
                        int(item.get("subtotal_minor", 0))
                        for item in line_items
                        if isinstance(item, dict)
                    )
                    tax_minor = sum(
                        int(item.get("tax_minor", 0))
                        for item in line_items
                        if isinstance(item, dict)
                    )
                else:
                    rate = int(order["tax_rate_basis_points"] or 0)
                    tax_minor = (
                        round(int(order["amount_minor"]) * rate / (10000 + rate)) if rate else 0
                    )
                    subtotal_minor = int(order["amount_minor"]) - tax_minor
                invoice_id = uuid4()
                connection.execute(
                    text(
                        """INSERT INTO invoices
                        (invoice_id, account_id, tenant_id, payment_order_id, invoice_number,
                         issued_at, subtotal_minor, tax_minor, amount_minor, currency,
                         business_snapshot, tax_snapshot, line_items, document_url)
                        VALUES (:invoice, :account, :tenant, :order, :number, :now, :subtotal,
                                :tax, :total, :currency, CAST(:business AS jsonb),
                                CAST(:tax_snapshot AS jsonb), CAST(:line_items AS jsonb),
                                :document_url)
                        ON CONFLICT (payment_order_id) DO NOTHING"""
                    ),
                    {
                        "invoice": invoice_id,
                        "account": order["account_id"],
                        "tenant": order["tenant_id"],
                        "order": order["payment_order_id"],
                        "number": f"WINV-{now:%Y%m}-{invoice_id.hex[:12].upper()}",
                        "now": now,
                        "subtotal": subtotal_minor,
                        "tax": tax_minor,
                        "total": order["amount_minor"],
                        "currency": order["currency"],
                        "business": json.dumps(dict(profile)),
                        "tax_snapshot": json.dumps(
                            {
                                "rate_basis_points": int(order["tax_rate_basis_points"] or 0),
                                "tax_minor": tax_minor,
                                "tax_inclusive": not tax_exclusive_b2b,
                            }
                        ),
                        "line_items": json.dumps(line_items if tax_exclusive_b2b else []),
                        "document_url": (
                            f"/api/v1/business/tenants/{order['tenant_id']}"
                            f"/invoices/{invoice_id}.txt"
                        ),
                    },
                )
            connection.execute(
                text(
                    """UPDATE payment_orders SET state='CONFIRMED', updated_at=:now
                    WHERE payment_order_id=:order"""
                ),
                {"now": now, "order": order["payment_order_id"]},
            )
            order_lines = order.get("line_items")
            postpaid_platform_invoice = bool(
                order["revenue_type"] == "SUBSCRIPTION"
                and order.get("billing_period_end") is not None
            )
            renews_store_seats = bool(
                (order["revenue_type"] == "SUBSCRIPTION" and not postpaid_platform_invoice)
                or (
                    order["revenue_type"] == "B2B_CHECKOUT"
                    and isinstance(order_lines, list)
                    and any(
                        isinstance(item, dict) and item.get("code") == "STORE_SEATS"
                        for item in order_lines
                    )
                )
            )
            if order["tenant_id"] is not None and renews_store_seats:
                connection.execute(
                    text(
                        """UPDATE business_subscriptions
                        SET state='ACTIVE', next_billing_at=:now + INTERVAL '1 month',
                            trial_ends_at=NULL, platform_fee_payment_order_id=:payment_order,
                            store_seat_count=CASE WHEN :store_seats > 0 THEN :store_seats
                              ELSE store_seat_count END,
                            next_store_seat_count=NULL, plan_code=COALESCE(
                              (SELECT plan_code FROM platform_pricing_settings
                               WHERE pricing_id=:pricing_id), plan_code), updated_at=:now
                        WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {
                        "now": now,
                        "tenant": order["tenant_id"],
                        "account": order["account_id"],
                        "payment_order": order["payment_order_id"],
                        "store_seats": int(order.get("store_seat_count") or 0),
                        "pricing_id": order.get("platform_pricing_id"),
                    },
                )
            elif order["tenant_id"] is not None and postpaid_platform_invoice:
                connection.execute(
                    text(
                        """UPDATE business_subscriptions
                           SET state='ACTIVE', platform_fee_payment_order_id=:payment_order,
                               updated_at=:now
                           WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {
                        "now": now,
                        "tenant": order["tenant_id"],
                        "account": order["account_id"],
                        "payment_order": order["payment_order_id"],
                    },
                )
            self._enqueue_purchase_confirmation(
                connection,
                order=dict(order),
                receipt_id=receipt_id,
                receipt_number=f"WRC-{receipt_id.hex[:16].upper()}",
            )
            connection.execute(
                text(
                    """INSERT INTO audit_events
                    (account_id, tenant_id, actor_type, action, target_type,
                     target_id, reason, occurred_at)
                    VALUES (:account, :tenant, 'SYSTEM', :action,
                            'PAYMENT_ORDER', :order, :reason, :now)"""
                ),
                {
                    "account": order["account_id"],
                    "tenant": order["tenant_id"],
                    "order": order["payment_order_id"],
                    "action": (
                        "BUSINESS_POSTPAID_PLATFORM_INVOICE_PAID"
                        if postpaid_platform_invoice
                        else (
                            "BUSINESS_B2B_TRYON_CREDITS_CONFIRMED"
                            if order["revenue_type"] == "B2B_TRYON_CREDITS"
                            else (
                                "BUSINESS_B2B_CHECKOUT_CONFIRMED"
                                if order["revenue_type"] == "B2B_CHECKOUT"
                                else (
                                    "BUSINESS_PLATFORM_FEE_PAID"
                                    if order["revenue_type"] == "SUBSCRIPTION"
                                    else "WALLET_TOPUP_CREDITED"
                                )
                            )
                        )
                    ),
                    "reason": (
                        "Gateway-confirmed payment settled the postpaid platform invoice."
                        if postpaid_platform_invoice
                        else (
                            "Gateway-confirmed payment credited prepaid B2B try-ons."
                            if order["revenue_type"] == "B2B_TRYON_CREDITS"
                            else (
                                "Gateway-confirmed business checkout recorded store seats "
                                "and try-on credits."
                                if order["revenue_type"] == "B2B_CHECKOUT"
                                else (
                                    "Gateway-confirmed prepaid platform fee activated "
                                    "business access."
                                    if order["revenue_type"] == "SUBSCRIPTION"
                                    else "Gateway-confirmed payment credited the wallet."
                                )
                            )
                        )
                    ),
                    "now": now,
                },
            )
        return {
            "accepted": True,
            "credited": order["revenue_type"] != "SUBSCRIPTION",
            "activated": renews_store_seats or postpaid_platform_invoice,
            "receipt_id": receipt_id,
        }

    @staticmethod
    def _enqueue_purchase_confirmation(
        connection: Connection,
        *,
        order: dict[str, object],
        receipt_id: UUID,
        receipt_number: str,
    ) -> None:
        """Persist an email job in the payment transaction, once per receipt.

        The notification worker performs delivery after commit.  Keeping the outbox
        write in this transaction means a failed or rolled-back payment cannot email a
        false confirmation, and the deduplication key protects against duplicate gateway
        events.
        """
        if order["tenant_id"] is not None:
            recipient_row = (
                connection.execute(
                    text(
                        """SELECT legal_name, billing_email FROM business_profiles
                           WHERE tenant_id=:tenant AND account_id=:account"""
                    ),
                    {"tenant": order["tenant_id"], "account": order["account_id"]},
                )
                .mappings()
                .one_or_none()
            )
            if recipient_row is None or not str(recipient_row["billing_email"]).strip():
                return
            recipient = str(recipient_row["billing_email"])
            name = str(recipient_row["legal_name"])
        else:
            recipient = connection.execute(
                text(
                    """SELECT normalized_value FROM principal_identities
                       WHERE account_id=:account AND channel='EMAIL' AND verified_at IS NOT NULL
                       ORDER BY verified_at DESC NULLS LAST LIMIT 1"""
                ),
                {"account": order["account_id"]},
            ).scalar_one_or_none()
            if not recipient:
                return
            recipient = str(recipient)
            name = "there"

        variables = {
            "name": name,
            "receipt_number": receipt_number,
            **payment_confirmation_details(order),
        }
        connection.execute(
            text(
                """INSERT INTO communication_jobs
                   (job_id, channel, template_key, recipient, variables, metadata,
                    deduplication_key, scheduled_at, created_at, updated_at)
                   VALUES (:job, 'EMAIL', 'PAYMENT_CONFIRMED', :recipient,
                           CAST(:variables AS jsonb), CAST(:metadata AS jsonb),
                           :dedupe, now(), now(), now())
                   ON CONFLICT (deduplication_key) WHERE deduplication_key IS NOT NULL
                   DO NOTHING"""
            ),
            {
                "job": uuid4(),
                "recipient": recipient,
                "variables": json.dumps(variables),
                "metadata": json.dumps(
                    {
                        "payment_order_id": str(order["payment_order_id"]),
                        "receipt_id": str(receipt_id),
                    }
                ),
                "dedupe": f"payment-confirmation:{order['payment_order_id']}",
            },
        )

    @staticmethod
    def _apply_refund(
        connection: Connection,
        *,
        order: dict[str, object],
        provider_refund_id: str,
        amount_minor: int,
        now: datetime,
    ) -> dict[str, object]:
        execute = connection.execute
        if order["state"] == "REFUNDED":
            return {"accepted": True, "refunded": False, "duplicate": True}
        if order["state"] != "CONFIRMED" or amount_minor != order["amount_minor"]:
            refund_id = uuid4()
            execute(
                text(
                    """INSERT INTO payment_refunds
                    (refund_id, account_id, payment_order_id, provider_refund_id,
                     amount_minor, tokens_reversed, status)
                    VALUES (:refund, :account, :order, :provider, :amount, 0, 'DISCREPANCY')
                    ON CONFLICT (payment_order_id) DO UPDATE SET
                        provider_refund_id=EXCLUDED.provider_refund_id,
                        amount_minor=EXCLUDED.amount_minor,
                        status='DISCREPANCY', updated_at=:now"""
                ),
                {
                    "refund": refund_id,
                    "account": order["account_id"],
                    "order": order["payment_order_id"],
                    "provider": provider_refund_id,
                    "amount": amount_minor,
                    "now": now,
                },
            )
            execute(
                text(
                    """INSERT INTO payment_reconciliation_cases
                    (account_id, payment_order_id, kind, detail)
                    VALUES (:account, :order, 'REFUND_MISMATCH', :detail)"""
                ),
                {
                    "account": order["account_id"],
                    "order": order["payment_order_id"],
                    "detail": "Refund amount or payment state did not match the confirmed order.",
                },
            )
            return {"accepted": True, "refunded": False, "discrepancy": True}
        credits = execute(
            text(
                """SELECT wallet_id, bucket_id, amount, operation_key
                FROM ledger_entries WHERE account_id=:account AND entry_type='CREDIT'
                  AND operation_key LIKE :operation"""
            ),
            {"account": order["account_id"], "operation": f"topup:{order['payment_order_id']}:%"},
        ).mappings()
        reversed_tokens = 0
        for credit in credits:
            execute(
                text(
                    """INSERT INTO ledger_entries
                    (account_id, tenant_id, wallet_id, bucket_id, entry_type, amount, operation_key)
                    VALUES (:account, :tenant, :wallet, :bucket, 'DEBIT', :amount, :key)"""
                ),
                {
                    "account": order["account_id"],
                    "tenant": order["tenant_id"],
                    "wallet": credit["wallet_id"],
                    "bucket": credit["bucket_id"],
                    "amount": -int(credit["amount"]),
                    "key": f"refund:{order['payment_order_id']}:{credit['bucket_id']}",
                },
            )
            reversed_tokens += int(credit["amount"])
        execute(
            text(
                """INSERT INTO payment_refunds
                (account_id, payment_order_id, provider_refund_id, amount_minor,
                 tokens_reversed, status)
                VALUES (:account, :order, :provider, :amount, :tokens, 'RESOLVED')
                ON CONFLICT (payment_order_id) DO UPDATE SET
                    provider_refund_id=EXCLUDED.provider_refund_id,
                    amount_minor=EXCLUDED.amount_minor,
                    tokens_reversed=EXCLUDED.tokens_reversed,
                    status='RESOLVED', updated_at=:now"""
            ),
            {
                "account": order["account_id"],
                "order": order["payment_order_id"],
                "provider": provider_refund_id,
                "amount": amount_minor,
                "tokens": reversed_tokens,
                "now": now,
            },
        )
        execute(
            text(
                """UPDATE payment_orders SET state='REFUNDED', updated_at=:now
                WHERE payment_order_id=:order"""
            ),
            {"now": now, "order": order["payment_order_id"]},
        )
        execute(
            text(
                "UPDATE invoices SET status='VOIDED', updated_at=:now WHERE payment_order_id=:order"
            ),
            {"now": now, "order": order["payment_order_id"]},
        )
        if order["revenue_type"] == "SUBSCRIPTION" and order["tenant_id"] is not None:
            execute(
                text(
                    """UPDATE business_subscriptions
                    SET state='PAYMENT_DUE', platform_fee_payment_order_id=NULL, updated_at=:now
                    WHERE tenant_id=:tenant AND account_id=:account
                      AND platform_fee_payment_order_id=:order"""
                ),
                {
                    "now": now,
                    "tenant": order["tenant_id"],
                    "account": order["account_id"],
                    "order": order["payment_order_id"],
                },
            )
        execute(
            text(
                """UPDATE payment_reconciliation_cases
                SET status='RESOLVED', resolved_at=:now, updated_at=:now
                WHERE payment_order_id=:order AND status='OPEN'"""
            ),
            {"now": now, "order": order["payment_order_id"]},
        )
        execute(
            text(
                """INSERT INTO audit_events
                (account_id, tenant_id, actor_type, action, target_type,
                 target_id, reason, occurred_at)
                VALUES (:account, :tenant, 'SYSTEM', :action,
                        'PAYMENT_ORDER', :order, :reason, :now)"""
            ),
            {
                "account": order["account_id"],
                "tenant": order["tenant_id"],
                "order": order["payment_order_id"],
                "action": (
                    "BUSINESS_PLATFORM_FEE_REFUNDED"
                    if order["revenue_type"] == "SUBSCRIPTION"
                    else "WALLET_REFUND_REVERSED"
                ),
                "reason": (
                    "Gateway-confirmed platform-fee refund removed prepaid business access."
                    if order["revenue_type"] == "SUBSCRIPTION"
                    else "Gateway-confirmed refund reversed the original wallet credit."
                ),
                "now": now,
            },
        )
        return {"accepted": True, "refunded": True, "tokens_reversed": reversed_tokens}

    def _consumer_billing_rows(
        self, account_id: UUID, *, limit: int | None = None, offset: int = 0
    ) -> tuple[dict[str, object], ...]:
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        """SELECT o.payment_order_id, o.state, o.amount_minor, o.currency,
                              o.purchased_tokens + o.promo_tokens AS tokens,
                              o.created_at, o.updated_at, p.name AS package_name,
                              r.receipt_id, r.receipt_number, r.provider_payment_id,
                              r.issued_at AS paid_at,
                              f.provider_refund_id, f.status AS refund_status
                       FROM payment_orders o
                       LEFT JOIN retail_tryon_packages p
                         ON p.retail_package_id=o.retail_package_id
                       LEFT JOIN payment_receipts r
                         ON r.payment_order_id=o.payment_order_id
                       LEFT JOIN payment_refunds f
                         ON f.payment_order_id=o.payment_order_id
                       WHERE o.account_id=:account AND o.tenant_id IS NULL
                       ORDER BY o.created_at DESC, o.payment_order_id DESC
                       LIMIT :limit OFFSET :offset"""
                    ),
                    {"account": account_id, "limit": limit, "offset": offset},
                )
                .mappings()
                .all()
            )
        return tuple(dict(row) for row in rows)

    def consumer_billing_history(
        self, account_id: UUID, *, page: int = 1, page_size: int = 10
    ) -> dict[str, object]:
        if page < 1 or not 1 <= page_size <= 50:
            raise TopUpError("INVALID_PAGE", "Invalid billing history page requested.")
        offset = (page - 1) * page_size
        rows = self._consumer_billing_rows(account_id, limit=page_size + 1, offset=offset)
        has_next = len(rows) > page_size
        return {
            "items": rows[:page_size],
            "page": page,
            "page_size": page_size,
            "has_previous": page > 1,
            "has_next": has_next,
        }

    def consumer_billing_report(self, account_id: UUID) -> tuple[dict[str, object], ...]:
        return self._consumer_billing_rows(account_id)

    def consumer_order_status(self, account_id: UUID, payment_order_id: UUID) -> dict[str, object]:
        def read_order() -> dict[str, object] | None:
            with self.engine.connect() as connection:
                current = (
                    connection.execute(
                        text(
                            """SELECT o.payment_order_id, o.provider_order_id, o.state,
                                  o.amount_minor, o.currency,
                                  o.purchased_tokens + o.promo_tokens AS tokens,
                                  r.receipt_id, r.receipt_number, r.issued_at AS paid_at
                           FROM payment_orders o
                           LEFT JOIN payment_receipts r
                             ON r.payment_order_id=o.payment_order_id
                           WHERE o.payment_order_id=:order AND o.account_id=:account
                             AND o.tenant_id IS NULL"""
                        ),
                        {"order": payment_order_id, "account": account_id},
                    )
                    .mappings()
                    .one_or_none()
                )
            return dict(current) if current else None

        row = read_order()
        if row is None:
            raise TopUpError("PAYMENT_ORDER_UNAVAILABLE", "Payment order is unavailable.")
        fetch_order_payments = getattr(self.gateway, "fetch_order_payments", None)
        if row["state"] in {"PENDING", "FAILED"} and callable(fetch_order_payments):
            payments = fetch_order_payments(str(row["provider_order_id"]))
            captured = next(
                (
                    payment
                    for payment in payments
                    if (payment.get("captured") is True or payment.get("status") == "captured")
                    and str(payment.get("order_id", "")) == str(row["provider_order_id"])
                    and int(payment.get("amount", -1)) == int(row["amount_minor"])
                    and str(payment.get("currency", "")).upper() == str(row["currency"]).upper()
                ),
                None,
            )
            if captured and captured.get("id"):
                self._accept_verified_event(
                    event_id=f"reconcile:{captured['id']}",
                    provider_order_id=str(row["provider_order_id"]),
                    status="CONFIRMED",
                    provider_payment_id=str(captured["id"]),
                    payment_amount=int(captured["amount"]),
                    payment_currency=str(captured["currency"]),
                )
                row = read_order()
                if row is None:
                    raise TopUpError("PAYMENT_ORDER_UNAVAILABLE", "Payment order is unavailable.")
        row.pop("provider_order_id", None)
        return row

    def reconciliation(self, principal_id: UUID, tenant_id: UUID) -> dict[str, object]:
        with self.engine.connect() as connection:
            try:
                account_id = require_tenant_scope(connection, principal_id, tenant_id).account_id
            except TenantScopeError:
                raise TopUpError("RECONCILIATION_UNAVAILABLE", "Resource unavailable.") from None
            rows = connection.execute(
                text(
                    """SELECT o.payment_order_id, o.state AS payment_status,
                              i.status AS invoice_status, r.status AS refund_status,
                              r.amount_minor AS refund_amount_minor, r.tokens_reversed,
                              c.kind AS discrepancy_kind, c.status AS discrepancy_status
                    FROM payment_orders o
                    LEFT JOIN invoices i ON i.payment_order_id=o.payment_order_id
                    LEFT JOIN payment_refunds r ON r.payment_order_id=o.payment_order_id
                    LEFT JOIN payment_reconciliation_cases c
                      ON c.payment_order_id=o.payment_order_id AND c.status='OPEN'
                    WHERE o.account_id=:account AND o.tenant_id=:tenant
                    ORDER BY o.created_at DESC"""
                ),
                {"account": account_id, "tenant": tenant_id},
            ).mappings()
            return {"items": tuple(dict(row) for row in rows)}

    def billing_history(
        self, principal_id: UUID, tenant_id: UUID, billing_month: date
    ) -> dict[str, object]:
        """Return a business's monthly bills, prepaid purchases, and current accrual."""
        period_start = datetime(billing_month.year, billing_month.month, 1, tzinfo=UTC)
        next_month = (
            date(billing_month.year + 1, 1, 1)
            if billing_month.month == 12
            else date(billing_month.year, billing_month.month + 1, 1)
        )
        period_end = datetime(next_month.year, next_month.month, 1, tzinfo=UTC)
        now = datetime.now(UTC)
        projected_through: datetime | None = None

        with self.engine.connect() as connection:
            try:
                account_id = require_tenant_scope(connection, principal_id, tenant_id).account_id
            except TenantScopeError:
                raise TopUpError("BILLING_HISTORY_UNAVAILABLE", "Resource unavailable.") from None
            outstanding = (
                connection.execute(
                    text(
                        """SELECT COALESCE(sum(amount_minor), 0) AS amount_minor,
                                  count(*) AS bill_count,
                                  COALESCE(sum(amount_minor) FILTER (WHERE due_at < :now), 0)
                                    AS overdue_minor,
                                  count(*) FILTER (WHERE due_at < :now) AS overdue_count
                           FROM payment_orders
                           WHERE account_id=:account AND tenant_id=:tenant
                             AND revenue_type='SUBSCRIPTION' AND state='PENDING'"""
                    ),
                    {"account": account_id, "tenant": tenant_id, "now": now},
                )
                .mappings()
                .one()
            )
            platform_billings = tuple(
                connection.execute(
                    text(
                        """SELECT o.payment_order_id, o.state, o.amount_minor, o.currency, o.due_at,
                                  o.billing_period_start, o.billing_period_end,
                                  invoice.invoice_id, invoice.invoice_number,
                                  receipt.issued_at AS paid_at
                           FROM payment_orders o
                           LEFT JOIN invoices invoice ON invoice.payment_order_id=o.payment_order_id
                           LEFT JOIN payment_receipts receipt
                             ON receipt.payment_order_id=o.payment_order_id
                           WHERE o.account_id=:account AND o.tenant_id=:tenant
                             AND o.revenue_type='SUBSCRIPTION'
                             AND o.billing_period_start >= :period_start
                             AND o.billing_period_start < :period_end
                           ORDER BY o.billing_period_start DESC, o.created_at DESC"""
                    ),
                    {
                        "account": account_id,
                        "tenant": tenant_id,
                        "period_start": period_start,
                        "period_end": period_end,
                    },
                ).mappings()
            )
            tryon_purchases = tuple(
                connection.execute(
                    text(
                        """SELECT o.payment_order_id, o.state, o.amount_minor, o.currency,
                                  o.revenue_type, o.try_on_count,
                                  COALESCE(o.purchased_tokens, 0) + COALESCE(o.promo_tokens, 0)
                                    AS ordered_tokens,
                                  receipt.receipt_number, receipt.issued_at AS paid_at, o.created_at
                           FROM payment_orders o
                           LEFT JOIN payment_receipts receipt
                             ON receipt.payment_order_id=o.payment_order_id
                           WHERE o.account_id=:account AND o.tenant_id=:tenant
                             AND o.revenue_type IN
                               ('B2B_TRYON_CREDITS', 'B2B_CHECKOUT', 'TOKEN_PURCHASE')
                             AND o.created_at >= :period_start AND o.created_at < :period_end
                           ORDER BY o.created_at DESC, o.payment_order_id DESC"""
                    ),
                    {
                        "account": account_id,
                        "tenant": tenant_id,
                        "period_start": period_start,
                        "period_end": period_end,
                    },
                ).mappings()
            )
            projection_rows: tuple[dict[str, object], ...] = ()
            if period_start <= now < period_end:
                projected_through = min(
                    period_end,
                    datetime(now.year, now.month, now.day, tzinfo=UTC) + timedelta(days=1),
                )
                projection_rows = tuple(
                    dict(row)
                    for row in connection.execute(
                        text(
                            """SELECT monthly_fee_minor, gst_basis_points, active_from, active_until
                               FROM business_store_fee_periods
                               WHERE account_id=:account AND tenant_id=:tenant
                                 AND active_from < :projected_through
                                 AND (active_until IS NULL OR active_until > :period_start)"""
                        ),
                        {
                            "account": account_id,
                            "tenant": tenant_id,
                            "period_start": period_start,
                            "projected_through": projected_through,
                        },
                    ).mappings()
                )

        subtotal_minor = tax_minor = active_days = 0
        if projected_through is not None:
            days_in_month = monthrange(billing_month.year, billing_month.month)[1]
            for row in projection_rows:
                active_from = max(cast(datetime, row["active_from"]), period_start)
                active_until = min(
                    cast(datetime | None, row["active_until"]) or period_end, projected_through
                )
                days = max((active_until.date() - active_from.date()).days, 1)
                subtotal = round(cast(int, row["monthly_fee_minor"]) * days / days_in_month)
                subtotal_minor += subtotal
                tax_minor += round(subtotal * cast(int, row["gst_basis_points"]) / 10_000)
                active_days += days
        return {
            "billing_month": billing_month.replace(day=1),
            "is_current_month": bool(period_start <= now < period_end),
            "projected_through": projected_through,
            "summary": {
                "outstanding_platform_minor": cast(int, outstanding["amount_minor"]),
                "outstanding_platform_count": cast(int, outstanding["bill_count"]),
                "overdue_platform_minor": cast(int, outstanding["overdue_minor"]),
                "overdue_platform_count": cast(int, outstanding["overdue_count"]),
                "current_prorated_minor": subtotal_minor + tax_minor,
                "platform_billings_minor": sum(
                    cast(int, row["amount_minor"]) for row in platform_billings
                ),
                "tryon_purchases_minor": sum(
                    cast(int, row["amount_minor"]) for row in tryon_purchases
                ),
            },
            "current_prorated": {
                "active_store_periods": len(projection_rows),
                "active_days": active_days,
                "subtotal_minor": subtotal_minor,
                "tax_minor": tax_minor,
                "amount_minor": subtotal_minor + tax_minor,
            },
            "platform_billings": tuple(dict(row) for row in platform_billings),
            "tryon_purchases": tuple(dict(row) for row in tryon_purchases),
        }

    def receipt(self, principal_id: UUID, tenant_id: UUID, receipt_id: UUID) -> dict[str, object]:
        with self.engine.connect() as connection:
            try:
                account_id = require_tenant_scope(connection, principal_id, tenant_id).account_id
            except TenantScopeError:
                raise TopUpError("RECEIPT_UNAVAILABLE", "Resource unavailable.") from None
            row = (
                connection.execute(
                    text(
                        """SELECT receipt_number, provider_payment_id, amount_minor, currency,
                              tokens_credited, issued_at
                    FROM payment_receipts WHERE receipt_id=:receipt AND account_id=:account"""
                    ),
                    {"receipt": receipt_id, "account": account_id},
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise TopUpError("RECEIPT_UNAVAILABLE", "Resource unavailable.")
            return dict(row)

    def invoice(self, principal_id: UUID, tenant_id: UUID, invoice_id: UUID) -> dict[str, object]:
        with self.engine.connect() as connection:
            try:
                account_id = require_tenant_scope(connection, principal_id, tenant_id).account_id
            except TenantScopeError:
                raise TopUpError("INVOICE_UNAVAILABLE", "Resource unavailable.") from None
            row = (
                connection.execute(
                    text(
                        """SELECT invoice_number, issued_at, subtotal_minor, tax_minor,
                              amount_minor, currency, business_snapshot, tax_snapshot
                    FROM invoices WHERE invoice_id=:invoice AND account_id=:account
                      AND tenant_id=:tenant"""
                    ),
                    {"invoice": invoice_id, "account": account_id, "tenant": tenant_id},
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise TopUpError("INVOICE_UNAVAILABLE", "Resource unavailable.")
            return dict(row)
