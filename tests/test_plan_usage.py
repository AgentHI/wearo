from datetime import datetime
from pathlib import Path

import pytest

from apps.api.wearo_api.plan_usage import (
    BUSINESS_REPORTING_TIMEZONE,
    UserCategoryCounts,
    usage_snapshot,
)


def test_usage_snapshot_explains_before_and_after_billable_action() -> None:
    snapshot = usage_snapshot(
        plan_code="LAUNCH",
        token_balance=105,
        tokens_used=40,
        preview_limit=10,
        previews_used=4,
        action_code="TRY_ON",
        action_cost=20,
        tokens_purchased=200,
        reporting_hours=48,
        provider_cost_usd_micros=120_000,
    )
    assert snapshot.previews_remaining == 6
    assert snapshot.balance_after_action == 85
    assert snapshot.tokens_purchased == 200
    assert snapshot.average_tokens_per_preview == 10
    assert snapshot.estimated_previews == 10
    assert snapshot.average_previews_per_day == 2
    assert snapshot.average_previews_per_hour == pytest.approx(0.0833, rel=0.01)
    assert snapshot.provider_cost_usd_micros == 120_000
    assert snapshot.average_provider_cost_usd_micros == 30_000


def test_unlimited_preview_plan_has_no_misleading_remaining_count() -> None:
    snapshot = usage_snapshot(
        plan_code="UNLIMITED",
        token_balance=0,
        tokens_used=0,
        preview_limit=None,
        previews_used=25,
    )
    assert snapshot.previews_remaining is None
    assert snapshot.balance_after_action is None


def test_usage_snapshot_uses_the_current_action_rate_before_any_try_on_completes() -> None:
    snapshot = usage_snapshot(
        plan_code="BUSINESS",
        token_balance=1000,
        tokens_used=0,
        preview_limit=None,
        previews_used=0,
        action_code="TRY_ON",
        action_cost=20,
    )

    assert snapshot.average_tokens_per_preview is None
    assert snapshot.estimated_previews == 50


def test_usage_snapshot_carries_lifetime_user_category_totals() -> None:
    categories = UserCategoryCounts(unknown=2, basic=3, premium=4, luxury=1, ultra_luxury=1)
    snapshot = usage_snapshot(
        plan_code="LAUNCH",
        token_balance=0,
        tokens_used=0,
        preview_limit=None,
        previews_used=0,
        total_unique_users=11,
        users_by_category=categories,
    )

    assert snapshot.total_unique_users == 11
    assert snapshot.users_by_category == categories


def test_business_usage_uses_each_table_actual_timestamp_columns() -> None:
    source = Path("apps/api/wearo_api/plan_usage.py").read_text()
    assert "business_sponsored_tryons sponsored" in source
    assert "business_sponsored_sessions session" in source
    assert "job.job_id = sponsored.render_job_id" in source
    assert "job.account_id = session.consumer_account_id" not in source
    assert "usage.action_code = :action" in source
    assert "COALESCE(sum(usage.token_cost) FILTER (" in source
    assert "count(DISTINCT session.participant_id)" in source
    assert "job.created_at >= :today_start" in source
    assert "OR job.created_at >= :period_start" in source
    assert "OR job.created_at < :period_end" in source
    assert "participant.anonymized_at IS NULL" in source
    assert "consumer.product_category = 'ultra_luxury'" in source
    assert "session.store_id = CAST(:store AS uuid)" in source
    assert "session.participant_id = participant.participant_id" in source


def test_business_reporting_timezone_is_ist() -> None:
    boundary = datetime(2026, 10, 25, tzinfo=BUSINESS_REPORTING_TIMEZONE).utcoffset()
    assert boundary is not None and boundary.total_seconds() == 19_800
