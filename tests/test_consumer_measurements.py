from pathlib import Path

import pytest

from apps.api.wearo_api.consumer_measurements import (
    MEASUREMENT_FIELDS,
    ConsumerMeasurementError,
    ConsumerMeasurementService,
)


def test_measurement_fields_are_category_specific() -> None:
    assert ConsumerMeasurementService._fields("SAREE") == (
        "bust",
        "shoulder",
        "armhole",
        "sleeve_length",
        "blouse_length",
        "waist",
        "hips",
        "petticoat_length",
    )
    assert ConsumerMeasurementService._fields("KURTI") == MEASUREMENT_FIELDS["KURTI"]
    assert MEASUREMENT_FIELDS["BLOUSE"] != MEASUREMENT_FIELDS["LEHENGA"]


def test_unsupported_measurement_category_is_rejected() -> None:
    with pytest.raises(ConsumerMeasurementError, match="supported apparel category"):
        ConsumerMeasurementService._fields("MENS_SUIT")


def test_measurements_migration_is_private_and_category_scoped() -> None:
    migration = Path(
        "apps/api/migrations/versions/20261212_0113_consumer_measurements.py"
    ).read_text()

    assert '"consumer_measurements"' in migration
    assert '"classification": "private"' in migration
    assert "uq_consumer_measurements_account_category" in migration
    assert "ck_consumer_measurements_category" in migration


def test_consumer_shell_wires_native_measurement_sharing() -> None:
    source = Path("apps/web/src/consumer-app.js").read_text()

    assert 'pathname.startsWith("/app/measurements")' in source
    assert "/me/measurements/${encodeURIComponent(category.value)}" in source
    assert "Wearo.ai Measurement Card" in source
    assert "navigator.share" in source
