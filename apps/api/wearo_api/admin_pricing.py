from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from uuid import UUID, uuid4

from sqlalchemy import Engine, text
from sqlalchemy.engine import Connection

from .admin_organizations import ADMIN_ACTOR_ID, BUSINESS_TYPES


class AdminPricingError(ValueError):
    pass


@dataclass(frozen=True)
class PricingSnapshot:
    version: str
    amount_minor: int


def effective_purchase(snapshots: tuple[PricingSnapshot, ...], version: str) -> PricingSnapshot:
    return next(snapshot for snapshot in snapshots if snapshot.version == version)


def free_trial_try_on_count(monthly_fee_minor: int, try_on_cost_minor: int) -> int:
    if monthly_fee_minor < 0 or try_on_cost_minor <= 0:
        raise ValueError("The monthly fee must be non-negative and try-on cost must be positive.")
    return (monthly_fee_minor // 10) // try_on_cost_minor


class PostgresAdminPricing:
    _FALLBACK_TRY_ON_COST_MINOR = 250

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def current(self) -> dict[str, object]:
        now = datetime.now(UTC)
        with self.engine.connect() as connection:
            settings = connection.execute(
                text(
                    """SELECT * FROM platform_pricing_settings
                    WHERE effective_from <= :now
                      AND (effective_until IS NULL OR effective_until > :now)
                    ORDER BY business_type NULLS FIRST, plan_code"""
                ),
                {"now": now},
            ).mappings()
            packs = connection.execute(
                text(
                    """SELECT pack_id, code, purchased_tokens, promo_tokens, amount_minor,
                              currency, tax_rate_basis_points, discount_basis_points,
                              business_type, effective_from
                    FROM token_packs WHERE effective_from <= :now
                      AND (effective_until IS NULL OR effective_until > :now)
                    ORDER BY amount_minor, code"""
                ),
                {"now": now},
            ).mappings()
            tryon_prices = connection.execute(
                text(
                    """SELECT b2b_tryon_price_id, business_type, price_minor,
                              try_on_token_cost, gst_basis_points, effective_from, reason
                       FROM b2b_tryon_prices
                       WHERE effective_from <= :now AND effective_until IS NULL
                       ORDER BY business_type"""
                ),
                {"now": now},
            ).mappings()
            setting_items = []
            for row in settings:
                item = dict(row)
                token_cost = max(int(item["try_on_token_cost"]), 1)
                item["free_trial_try_ons"] = int(item["free_trial_tokens"]) // token_cost
                setting_items.append(item)
            return {
                "settings": setting_items,
                "b2b_tryon_prices": [dict(row) for row in tryon_prices],
                "token_packages": [dict(row) for row in packs],
            }

    def trial_allowance(self, monthly_fee_minor: int) -> dict[str, object]:
        with self.engine.connect() as connection:
            return self._trial_allowance(connection, monthly_fee_minor)

    def _trial_allowance(self, connection: Connection, monthly_fee_minor: int) -> dict[str, object]:
        if monthly_fee_minor < 0:
            raise AdminPricingError("The monthly fee must not be negative.")
        promoted_cost = connection.execute(
            text(
                """SELECT max(model_cost_usd) FROM (
                  SELECT r.release_id,
                    coalesce(sum((component.value->>'price_usd')::numeric)
                      FILTER (WHERE component.value->>'unit' = 'requests'), 0)
                    + coalesce(max((component.value->>'price_usd')::numeric)
                      FILTER (WHERE component.value->>'unit' = 'output_images'), 0)
                      AS model_cost_usd
                  FROM cost_lab.production_model_releases r
                  CROSS JOIN LATERAL jsonb_array_elements(r.pricing_snapshot) AS component(value)
                  WHERE r.retired_at IS NULL
                    AND component.value->>'unit' IN ('requests', 'output_images')
                    AND coalesce(nullif(component.value->>'price_usd', '')::numeric, 0) > 0
                  GROUP BY r.release_id
                ) promoted_models"""
            )
        ).scalar_one()
        fx_rate = connection.execute(
            text(
                """SELECT rate FROM cost_lab.fx_rates
                WHERE base_currency='USD' AND quote_currency='INR'
                ORDER BY fetched_at DESC LIMIT 1"""
            )
        ).scalar_one_or_none()
        if promoted_cost is not None and fx_rate is not None:
            cost_minor = max(
                1,
                int(
                    (Decimal(str(promoted_cost)) * Decimal(str(fx_rate)) * 100).to_integral_value(
                        rounding=ROUND_CEILING
                    )
                ),
            )
            source = "PROMOTED_MODEL"
        else:
            cost_minor = self._FALLBACK_TRY_ON_COST_MINOR
            source = "DEFAULT"
        trial_budget_minor = monthly_fee_minor // 10
        return {
            "free_trial_try_ons": free_trial_try_on_count(monthly_fee_minor, cost_minor),
            "trial_budget_minor": trial_budget_minor,
            "try_on_cost_minor": cost_minor,
            "try_on_cost_source": source,
        }

    def publish_settings(
        self,
        values: dict[str, object],
        reason: str,
        replaces_pricing_id: UUID | None = None,
    ) -> dict[str, object]:
        explanation = reason.strip()
        plan_code = str(values["plan_code"]).strip().upper()
        business_type = str(values["business_type"]).strip().upper()
        if not explanation or not plan_code or business_type not in BUSINESS_TYPES:
            raise AdminPricingError("Valid pricing values and a reason are required.")
        now, pricing_id = datetime.now(UTC), uuid4()
        with self.engine.begin() as connection:
            previous_try_on_cost: int | None = None
            if replaces_pricing_id:
                previous_try_on_cost = connection.execute(
                    text(
                        """SELECT try_on_token_cost FROM platform_pricing_settings
                        WHERE pricing_id=:pricing_id AND effective_until IS NULL"""
                    ),
                    {"pricing_id": replaces_pricing_id},
                ).scalar_one_or_none()
                if previous_try_on_cost is None:
                    raise AdminPricingError("This platform-fee plan is no longer active.")
                connection.execute(
                    text(
                        """UPDATE platform_pricing_settings
                        SET effective_until=:now, updated_at=:now
                        WHERE pricing_id=:pricing_id AND effective_until IS NULL"""
                    ),
                    {"now": now, "pricing_id": replaces_pricing_id},
                )
            else:
                previous_try_on_cost = connection.execute(
                    text(
                        """SELECT try_on_token_cost FROM platform_pricing_settings
                        WHERE business_type IS NOT DISTINCT FROM :business_type
                          AND effective_until IS NULL
                        ORDER BY effective_from DESC LIMIT 1"""
                    ),
                    {"business_type": business_type},
                ).scalar_one_or_none()
            try_on_cost = (
                int(values["try_on_token_cost"])
                if values.get("try_on_token_cost") is not None
                else int(previous_try_on_cost or 1)
            )
            allowance = self._trial_allowance(connection, int(values["monthly_fee_minor"]))
            free_trial_tokens = int(allowance["free_trial_try_ons"]) * try_on_cost
            connection.execute(
                text(
                    """UPDATE platform_pricing_settings SET effective_until=:now, updated_at=:now
                    WHERE business_type IS NOT DISTINCT FROM :business_type
                      AND effective_until IS NULL"""
                ),
                {"now": now, "business_type": business_type},
            )
            connection.execute(
                text(
                    """INSERT INTO platform_pricing_settings
                    (pricing_id, plan_code, business_type, monthly_fee_minor,
                     try_on_price_minor, try_on_token_cost, free_trial_tokens, trial_duration_days,
                     payment_grace_days, gst_basis_points, effective_from)
                    VALUES (:id, :plan, :business_type, :monthly_fee, :try_on_price,
                            :try_on_cost,
                            :trial_tokens, :trial_days, :grace_days, :gst, :now)"""
                ),
                {
                    "id": pricing_id,
                    "plan": plan_code,
                    "business_type": business_type,
                    "monthly_fee": values["monthly_fee_minor"],
                    "try_on_price": int(values.get("try_on_price_minor") or 0),
                    "try_on_cost": try_on_cost,
                    "trial_tokens": free_trial_tokens,
                    "trial_days": values["trial_duration_days"],
                    "grace_days": values["payment_grace_days"],
                    "gst": values["gst_basis_points"],
                    "now": now,
                },
            )
            audit_values = {**values, **allowance, "free_trial_tokens": free_trial_tokens}
            if replaces_pricing_id:
                audit_values["replaces_pricing_id"] = replaces_pricing_id
            self._audit(
                connection,
                "ADMIN_PRICING_UPDATED" if replaces_pricing_id else "ADMIN_PRICING_PUBLISHED",
                explanation,
                pricing_id,
                audit_values,
                now,
            )
        return {"pricing_id": pricing_id, "effective_from": now}

    def retire_settings(self, pricing_id: UUID, reason: str) -> dict[str, object]:
        explanation = reason.strip()
        if not explanation:
            raise AdminPricingError("A reason is required to remove a platform-fee plan.")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            retired = connection.execute(
                text(
                    """UPDATE platform_pricing_settings
                    SET effective_until=:now, updated_at=:now
                    WHERE pricing_id=:pricing_id AND effective_until IS NULL
                    RETURNING pricing_id"""
                ),
                {"now": now, "pricing_id": pricing_id},
            ).scalar_one_or_none()
            if retired is None:
                raise AdminPricingError("This platform-fee plan is no longer active.")
            self._audit(
                connection,
                "ADMIN_PRICING_RETIRED",
                explanation,
                pricing_id,
                {"pricing_id": pricing_id, "effective_until": now},
                now,
            )
        return {"pricing_id": pricing_id, "effective_until": now}

    def update_settings(
        self, pricing_id: UUID, values: dict[str, object], reason: str
    ) -> dict[str, object]:
        explanation = reason.strip()
        plan_code = str(values["plan_code"]).strip().upper()
        business_type = str(values["business_type"]).strip().upper()
        if not explanation or not plan_code or business_type not in BUSINESS_TYPES:
            raise AdminPricingError("Valid pricing values and a reason are required.")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            previous_try_on_cost = connection.execute(
                text(
                    """SELECT try_on_token_cost FROM platform_pricing_settings
                    WHERE pricing_id=:pricing_id AND effective_until IS NULL"""
                ),
                {"pricing_id": pricing_id},
            ).scalar_one_or_none()
            if previous_try_on_cost is None:
                raise AdminPricingError("This platform-fee plan is no longer active.")
            conflicting_plan = connection.execute(
                text(
                    """SELECT 1 FROM platform_pricing_settings
                    WHERE plan_code=:plan AND business_type IS NOT DISTINCT FROM :business_type
                      AND pricing_id != :pricing_id AND effective_until IS NULL"""
                ),
                {"plan": plan_code, "business_type": business_type, "pricing_id": pricing_id},
            ).scalar_one_or_none()
            if conflicting_plan:
                raise AdminPricingError(
                    "Another active platform-fee plan already uses this plan code and business "
                    "type."
                )
            try_on_cost = (
                int(values["try_on_token_cost"])
                if values.get("try_on_token_cost") is not None
                else int(previous_try_on_cost)
            )
            allowance = self._trial_allowance(connection, int(values["monthly_fee_minor"]))
            free_trial_tokens = int(allowance["free_trial_try_ons"]) * try_on_cost
            connection.execute(
                text(
                    """UPDATE platform_pricing_settings SET
                    plan_code=:plan, business_type=:business_type,
                    monthly_fee_minor=:monthly_fee, try_on_price_minor=:try_on_price,
                    try_on_token_cost=:try_on_cost,
                    free_trial_tokens=:trial_tokens, trial_duration_days=:trial_days,
                    payment_grace_days=:grace_days, gst_basis_points=:gst, updated_at=:now
                    WHERE pricing_id=:pricing_id AND effective_until IS NULL"""
                ),
                {
                    "pricing_id": pricing_id,
                    "plan": plan_code,
                    "business_type": business_type,
                    "monthly_fee": values["monthly_fee_minor"],
                    "try_on_price": int(values.get("try_on_price_minor") or 0),
                    "try_on_cost": try_on_cost,
                    "trial_tokens": free_trial_tokens,
                    "trial_days": values["trial_duration_days"],
                    "grace_days": values["payment_grace_days"],
                    "gst": values["gst_basis_points"],
                    "now": now,
                },
            )
            self._audit(
                connection,
                "ADMIN_PRICING_UPDATED",
                explanation,
                pricing_id,
                {**values, **allowance, "free_trial_tokens": free_trial_tokens},
                now,
            )
        return {"pricing_id": pricing_id, "updated_at": now}

    def publish_b2b_tryon_price(
        self,
        business_type: str,
        price_minor: int,
        gst_basis_points: int,
        reason: str,
    ) -> dict[str, object]:
        profile, explanation = business_type.strip().upper(), reason.strip()
        if (
            profile not in BUSINESS_TYPES
            or price_minor <= 0
            or not 0 <= gst_basis_points <= 10_000
            or not explanation
        ):
            raise AdminPricingError("Valid B2B try-on pricing values and a reason are required.")
        now, price_id = datetime.now(UTC), uuid4()
        with self.engine.begin() as connection:
            current_token_cost = connection.execute(
                text(
                    """SELECT try_on_token_cost FROM b2b_tryon_prices
                       WHERE business_type=:business_type AND effective_until IS NULL"""
                ),
                {"business_type": profile},
            ).scalar_one_or_none()
            connection.execute(
                text(
                    """UPDATE b2b_tryon_prices SET effective_until=:now
                       WHERE business_type=:business_type AND effective_until IS NULL"""
                ),
                {"now": now, "business_type": profile},
            )
            connection.execute(
                text(
                    """INSERT INTO b2b_tryon_prices
                       (b2b_tryon_price_id, business_type, price_minor, try_on_token_cost,
                        gst_basis_points, effective_from, reason)
                       VALUES (:id, :business_type, :price, :token_cost, :gst, :now, :reason)"""
                ),
                {
                    "id": price_id,
                    "business_type": profile,
                    "price": price_minor,
                    "token_cost": int(current_token_cost or 1),
                    "gst": gst_basis_points,
                    "now": now,
                    "reason": explanation,
                },
            )
            self._audit(
                connection,
                "ADMIN_B2B_TRYON_PRICE_PUBLISHED",
                explanation,
                price_id,
                {
                    "business_type": profile,
                    "price_minor": price_minor,
                    "gst_basis_points": gst_basis_points,
                },
                now,
            )
        return {"b2b_tryon_price_id": price_id, "effective_from": now}

    def publish_package(self, values: dict[str, object], reason: str) -> dict[str, object]:
        explanation = reason.strip()
        code = str(values["code"]).strip().upper()
        business_type = (
            str(values["business_type"]).strip().upper() if values.get("business_type") else None
        )
        if not explanation or not code or (business_type and business_type not in BUSINESS_TYPES):
            raise AdminPricingError("Valid package values and a reason are required.")
        now, pack_id = datetime.now(UTC), uuid4()
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """UPDATE token_packs SET effective_until=:now, updated_at=:now
                    WHERE code=:code AND business_type IS NOT DISTINCT FROM :business_type
                      AND effective_until IS NULL"""
                ),
                {"now": now, "code": code, "business_type": business_type},
            )
            connection.execute(
                text(
                    """INSERT INTO token_packs
                    (pack_id, code, purchased_tokens, promo_tokens, amount_minor, currency,
                     tax_rate_basis_points, discount_basis_points, business_type, effective_from)
                    VALUES (:id, :code, :purchased, :promo, :amount, 'INR', :gst,
                            :discount, :business_type, :now)"""
                ),
                {
                    "id": pack_id,
                    "code": code,
                    "purchased": values["purchased_tokens"],
                    "promo": values["promo_tokens"],
                    "amount": values["amount_minor"],
                    "gst": values["gst_basis_points"],
                    "discount": values["discount_basis_points"],
                    "business_type": business_type,
                    "now": now,
                },
            )
            self._audit(
                connection, "ADMIN_TOKEN_PACKAGE_PUBLISHED", explanation, pack_id, values, now
            )
        return {"pack_id": pack_id, "effective_from": now}

    @staticmethod
    def _audit(
        connection: object,
        action: str,
        reason: str,
        target: UUID,
        values: dict[str, object],
        now: datetime,
    ) -> None:
        connection.execute(  # type: ignore[attr-defined]
            text(
                """INSERT INTO audit_events
                (audit_event_id, actor_type, actor_id, action, target_type, target_id,
                 reason, after_summary, occurred_at)
                VALUES (:event, 'ADMIN', :actor, :action, 'PLATFORM_PRICING', :target,
                        :reason, CAST(:after AS jsonb), :now)"""
            ),
            {
                "event": uuid4(),
                "actor": ADMIN_ACTOR_ID,
                "action": action,
                "target": target,
                "reason": reason,
                "after": json.dumps(values, default=str),
                "now": now,
            },
        )
