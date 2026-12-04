from datetime import date

from apps.api.wearo_api.billing_scheduler_process import BillingEventScheduler


class CapturingTopUps:
    def __init__(self) -> None:
        self.run_dates: list[date] = []

    def run_postpaid_platform_billing(self, run_date: date) -> int:
        self.run_dates.append(run_date)
        return 3


class CapturingNotifications:
    def __init__(self) -> None:
        self.run_dates: list[date] = []

    def schedule_billing(self, run_date: date) -> int:
        self.run_dates.append(run_date)
        return 5


def test_billing_event_scheduler_runs_billing_and_email_events_for_the_same_day() -> None:
    run_date = date(2026, 12, 4)
    topups = CapturingTopUps()
    notifications = CapturingNotifications()

    result = BillingEventScheduler(topups, notifications).run(run_date)  # type: ignore[arg-type]

    assert topups.run_dates == [run_date]
    assert notifications.run_dates == [run_date]
    assert result.run_date == run_date
    assert result.platform_invoices == 3
    assert result.notifications_queued == 5
