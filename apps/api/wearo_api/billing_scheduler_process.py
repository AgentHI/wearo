from __future__ import annotations

import argparse
import logging
import os
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from .database import create_database_engine
from .environment import load_wearo_environment
from .notification_delivery import NotificationError, PostgresNotificationService
from .topups import (
    HttpPaymentGateway,
    PaymentGateway,
    PostgresTopUps,
    RazorpayPaymentGateway,
    TopUpError,
    UnavailablePaymentGateway,
)
from .worker_health import start_worker_health_server

LOGGER = logging.getLogger(__name__)


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"{name} is required")
    return value


def payment_gateway_from_env() -> PaymentGateway:
    razorpay_key_id = os.environ.get("RAZORPAY_KEY_ID", "").strip()
    razorpay_key_secret = os.environ.get("RAZORPAY_KEY_SECRET", "").strip()
    if razorpay_key_id and razorpay_key_secret:
        return RazorpayPaymentGateway(razorpay_key_id, razorpay_key_secret)
    endpoint = os.environ.get("WEARO_PAYMENT_ORDER_ENDPOINT", "").strip()
    api_key = os.environ.get("WEARO_PAYMENT_API_KEY", "").strip()
    if endpoint and api_key:
        return HttpPaymentGateway(endpoint, api_key)
    return UnavailablePaymentGateway()


@dataclass(frozen=True)
class BillingScheduleResult:
    run_date: date
    platform_invoices: int
    notifications_queued: int


class BillingEventScheduler:
    """Run the platform-billing and customer-email events for one UTC calendar day."""

    def __init__(
        self, topups: PostgresTopUps, notifications: PostgresNotificationService
    ) -> None:
        self.topups = topups
        self.notifications = notifications

    def run(self, run_date: date) -> BillingScheduleResult:
        # Both operations are idempotent. The billing flow uses its period key and the
        # notification outbox uses per-subscription deduplication keys, so a retry after
        # a process restart cannot send a duplicate customer email.
        return BillingScheduleResult(
            run_date=run_date,
            platform_invoices=self.topups.run_postpaid_platform_billing(run_date),
            notifications_queued=self.notifications.schedule_billing(run_date),
        )


def build_billing_event_scheduler(*, engine: Engine | None = None) -> BillingEventScheduler:
    load_wearo_environment()
    database_engine = engine or create_database_engine(
        _required("WEARO_DATABASE_URL"),
        application_name="wearo-billing-scheduler",
        pool_size=2,
    )
    webhook_secret = (
        os.environ.get("RAZORPAY_WEBHOOK_SECRET")
        or os.environ.get("WEARO_PAYMENT_WEBHOOK_SECRET", "")
    ).encode()
    return BillingEventScheduler(
        PostgresTopUps(
            database_engine,
            payment_gateway_from_env(),
            webhook_secret,
            os.environ.get("RAZORPAY_KEY_SECRET", "").encode(),
        ),
        PostgresNotificationService(database_engine),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Wearo daily billing-event scheduler")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--poll-seconds", type=float, default=300.0)
    args = parser.parse_args()
    if not 1 <= args.poll_seconds <= 3600:
        raise SystemExit("--poll-seconds must be between 1 and 3600")

    scheduler = build_billing_event_scheduler()
    if not args.once:
        start_worker_health_server(
            "billing-scheduler", int(os.environ.get("WEARO_BILLING_SCHEDULER_HEALTH_PORT", "8023"))
        )
    last_completed_date: date | None = None
    while True:
        run_date = datetime.now(UTC).date()
        if run_date != last_completed_date:
            try:
                result = scheduler.run(run_date)
            except (NotificationError, SQLAlchemyError, TopUpError):
                if args.once:
                    raise
                LOGGER.exception("Billing-event scheduler failed; retrying")
            else:
                last_completed_date = run_date
                print(
                    f"run_date={result.run_date.isoformat()} "
                    f"platform_invoices={result.platform_invoices} "
                    f"notifications_queued={result.notifications_queued}"
                )
                if args.once:
                    return
        if args.once:
            return
        time.sleep(args.poll_seconds)


if __name__ == "__main__":
    main()
