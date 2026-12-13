from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Engine, text

MeasurementCategory = str

MEASUREMENT_FIELDS: dict[MeasurementCategory, tuple[str, ...]] = {
    "BLOUSE": ("bust", "shoulder", "armhole", "sleeve_length", "blouse_length"),
    "SAREE": (
        "bust",
        "shoulder",
        "armhole",
        "sleeve_length",
        "blouse_length",
        "waist",
        "hips",
        "petticoat_length",
    ),
    "KURTI": ("bust", "waist", "hips", "shoulder", "sleeve_length", "kurti_length"),
    "LEHENGA": ("bust", "waist", "hips", "lehenga_length", "blouse_length"),
    "DRESS": ("bust", "waist", "hips", "shoulder", "sleeve_length", "dress_length"),
    "T_SHIRT": ("bust", "waist", "shoulder", "sleeve_length", "top_length"),
    "OTHER": ("bust", "waist", "hips", "shoulder", "length"),
}


class ConsumerMeasurementError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class MeasurementProfile:
    category: str
    person_name: str
    unit: str
    measurements: dict[str, float]
    updated_at: object

    def json(self) -> dict[str, object]:
        return {
            "category": self.category,
            "person_name": self.person_name,
            "unit": self.unit,
            "measurements": self.measurements,
            "updated_at": self.updated_at,
            "fields": list(MEASUREMENT_FIELDS[self.category]),
        }


class ConsumerMeasurementService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def get(self, account_id: UUID, category: str) -> MeasurementProfile | None:
        self._fields(category)
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """SELECT category, person_name, unit, measurements, updated_at
                       FROM consumer_measurements
                       WHERE account_id=:account AND category=:category"""
                ),
                {"account": account_id, "category": category},
            ).mappings().one_or_none()
        return self._profile(row) if row else None

    def save(
        self,
        account_id: UUID,
        category: str,
        person_name: str,
        unit: str,
        measurements: dict[str, float],
    ) -> MeasurementProfile:
        fields = self._fields(category)
        name = person_name.strip()
        if not 1 <= len(name) <= 120:
            raise ConsumerMeasurementError("MEASUREMENT_NAME_REQUIRED", "Enter the wearer’s name.")
        if unit != "CM":
            raise ConsumerMeasurementError(
                "MEASUREMENT_UNIT_INVALID", "Measurements are recorded in centimetres."
            )
        if set(measurements) != set(fields):
            raise ConsumerMeasurementError(
                "MEASUREMENT_FIELDS_INVALID", "Complete the measurements for this category."
            )
        values = {key: float(value) for key, value in measurements.items()}
        if any(not 10 <= value <= 300 for value in values.values()):
            raise ConsumerMeasurementError(
                "MEASUREMENT_VALUE_INVALID", "Enter each measurement between 10 and 300 cm."
            )
        with self.engine.begin() as connection:
            row = connection.execute(
                text(
                    """INSERT INTO consumer_measurements
                       (account_id, category, person_name, unit, measurements)
                       VALUES (:account,:category,:name,:unit,CAST(:measurements AS jsonb))
                       ON CONFLICT (account_id, category) DO UPDATE
                       SET person_name=EXCLUDED.person_name, unit=EXCLUDED.unit,
                           measurements=EXCLUDED.measurements, updated_at=now()
                       RETURNING category, person_name, unit, measurements, updated_at"""
                ),
                {
                    "account": account_id,
                    "category": category,
                    "name": name,
                    "unit": unit,
                    "measurements": json.dumps(values),
                },
            ).mappings().one()
        return self._profile(row)

    def delete(self, account_id: UUID, category: str) -> None:
        self._fields(category)
        with self.engine.begin() as connection:
            deleted = connection.execute(
                text(
                    """DELETE FROM consumer_measurements
                       WHERE account_id=:account AND category=:category"""
                ),
                {"account": account_id, "category": category},
            ).rowcount
        if not deleted:
            raise ConsumerMeasurementError(
                "MEASUREMENT_UNAVAILABLE", "No saved measurements exist for this category."
            )

    @staticmethod
    def _fields(category: str) -> tuple[str, ...]:
        fields = MEASUREMENT_FIELDS.get(category)
        if fields is None:
            raise ConsumerMeasurementError(
                "MEASUREMENT_CATEGORY_INVALID", "Choose a supported apparel category."
            )
        return fields

    @staticmethod
    def _profile(row: object) -> MeasurementProfile:
        value = dict(row)  # type: ignore[arg-type]
        return MeasurementProfile(
            str(value["category"]),
            str(value["person_name"]),
            str(value["unit"]),
            {key: float(amount) for key, amount in dict(value["measurements"]).items()},
            value["updated_at"],
        )
