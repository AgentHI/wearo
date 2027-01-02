# ruff: noqa: E501
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import UUID, uuid4

from sqlalchemy import Engine, text

from .beta_profile import PersonProfileService, ProfileError
from .consent import ConsentError, ConsentService
from .media_runtime import PostgresMediaRuntime
from .render_provider import OpenAIImageDesignAdapter, ProviderError, RenderResponse
from .retention import LifecycleError, RetentionService
from .tenant_scope import TenantScopeError, require_tenant_scope

logger = logging.getLogger(__name__)

DesignCategory = Literal["BLOUSE", "LEHENGA"]
DesignMode = Literal["STANDARD", "BLOUSE_VARIETIES"]
DesignReferenceRole = Literal["SAREE", "BLOUSE", "CLOTH"]
DESIGN_CATEGORIES: tuple[DesignCategory, ...] = (
    "BLOUSE",
    "LEHENGA",
)
DESIGN_CREDIT_COST = 3


class ConsumerDesignError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DesignAllowance:
    required_credits: int
    available_credits: int | None
    free_credits: int | None
    purchased_credits: int | None
    can_generate: bool
    unlimited: bool

    @property
    def notice(self) -> str:
        credit_word = "credit" if self.required_credits == 1 else "credits"
        return (
            f"This design uses {self.required_credits} try-on {credit_word}."
            if self.can_generate
            else f"This design needs {self.required_credits} try-on {credit_word}. Buy more try-ons to continue."
        )

    def json(self) -> dict[str, object]:
        return {
            "required_credits": self.required_credits,
            "available_credits": self.available_credits,
            "free_credits": self.free_credits,
            "purchased_credits": self.purchased_credits,
            "can_generate": self.can_generate,
            "unlimited": self.unlimited,
            "notice": self.notice,
        }


@dataclass(frozen=True)
class GeneratedDesign:
    content: bytes
    mime_type: str
    provider: str
    model: str
    provider_request_id: str | None
    usage: dict[str, object] | None


class DesignGenerator(Protocol):
    def generate(
        self,
        *,
        prompt: str,
        references: list[tuple[str, bytes, str]],
        safety_identifier: str,
        size: str,
    ) -> GeneratedDesign: ...


class OpenAIConsumerDesignGenerator:
    def __init__(self, adapter: OpenAIImageDesignAdapter) -> None:
        self.adapter = adapter

    def generate(
        self,
        *,
        prompt: str,
        references: list[tuple[str, bytes, str]],
        safety_identifier: str,
        size: str,
    ) -> GeneratedDesign:
        response: RenderResponse = self.adapter.generate(
            prompt=prompt,
            references=references,
            safety_identifier=safety_identifier,
            size=size,
        )
        return GeneratedDesign(
            response.image,
            response.mime_type,
            response.provider,
            response.model,
            response.request_id,
            response.usage,
        )


def compile_design_prompt(
    category: DesignCategory,
    prompt: str,
    customization: dict[str, str],
    *,
    design_mode: DesignMode = "STANDARD",
    use_saved_person_photo: bool = False,
    reference_roles: list[DesignReferenceRole] | tuple[DesignReferenceRole, ...] | None = None,
) -> str:
    if category not in DESIGN_CATEGORIES:
        raise ConsumerDesignError("INVALID_DESIGN_CATEGORY", "Choose a supported apparel category.")
    if design_mode not in {"STANDARD", "BLOUSE_VARIETIES"}:
        raise ConsumerDesignError("INVALID_DESIGN_MODE", "Choose a supported design presentation.")
    if design_mode == "BLOUSE_VARIETIES" and category != "BLOUSE":
        raise ConsumerDesignError(
            "INVALID_DESIGN_MODE", "Explore all varieties is available for blouse designs only."
        )
    clean_prompt = prompt.strip()
    effective_customization = customization
    blouse_reference_roles = (
        tuple(reference_roles) if reference_roles is not None else ("SAREE", "BLOUSE")
    )
    if blouse_reference_roles == ("CLOTH",):
        blouse_reference_description = "supplied blouse cloth reference"
        blouse_reference_context = (
            "A blouse cloth photo is supplied as a reference. Preserve its colour, weave, border, and motif direction "
            "while creating a blouse that works with the material."
        )
    elif blouse_reference_roles == ("SAREE",):
        blouse_reference_description = "supplied saree reference"
        blouse_reference_context = (
            "A saree photo is supplied as a reference. Use it for colour, border, and motif context "
            "while creating a blouse that complements it."
        )
    elif blouse_reference_roles == ("BLOUSE",):
        blouse_reference_description = "supplied blouse reference"
        blouse_reference_context = (
            "A blouse photo is supplied as a reference. Use it for the base construction while creating "
            "a finished blouse with the requested changes."
        )
    elif blouse_reference_roles == ("CLOTH", "BLOUSE"):
        blouse_reference_description = "supplied blouse cloth and blouse picture references"
        blouse_reference_context = (
            "A blouse cloth photo and an existing blouse picture are supplied as references. Preserve the cloth's colour, "
            "weave, border, and motif direction as the primary material source; use the blouse picture only for construction "
            "inspiration, and do not copy its colour or fabric over the supplied cloth."
        )
    elif not blouse_reference_roles:
        blouse_reference_description = "no garment photo"
        blouse_reference_context = (
            "No saree or blouse photo is supplied. Create the blouse from the written design request and "
            "selected options using a cohesive Indian fashion design."
        )
    else:
        blouse_reference_description = "supplied saree and blouse references"
        blouse_reference_context = (
            "The saree and blouse photos are supplied as references. Use the saree photo for colour, "
            "border, and motif context; use the blouse photo for its base construction. Create one blouse "
            "that complements the saree while applying the requested blouse changes."
        )
    parts = [f"The product category is fixed as {category.replace('_', ' ').title()}."]
    if category == "BLOUSE":
        if design_mode == "BLOUSE_VARIETIES":
            parts.extend(
                [
                    "Create exactly one large landscape Indian blouse lookbook board in a 3 by 2 grid of six generous photographic design tiles, with elegant warm-neutral gutters.",
                    (
                        f"Preserve useful fabric, colour, pattern, construction, border, embroidery, and drape details from the {blouse_reference_description} across every tile."
                        if blouse_reference_roles
                        else "Use a cohesive Indian blouse material palette and construction language across every tile."
                    ),
                    f"Show six distinct, wearable blouse variations that all complement the same {blouse_reference_description}. Apply the user's design request and selected customization options as the shared colour, material, embroidery, and styling direction across all six tiles, while varying the construction as named below. Use these exact tile names and concise detail lines in a clean cream caption band at the bottom of each tile: 1. Classic Square Neck — Square neck · elbow sleeve · button back; 2. V-Neck Tassel Back — V-neck · elbow sleeve · tassel tie back; 3. Collar Neck Keyhole Back — collar neck · short sleeve · keyhole back; 4. Puff Sleeve Traditional — square neck · puff sleeve · button back; 5. Embroidered Sleeve — sweetheart neck · embroidered elbow sleeve · plain back; 6. Boat Neck Teardrop Back — boat neck · elbow sleeve · teardrop back.",
                    "Make the captions clearly legible, correctly paired with their tile, and limited to the specified name and detail line. Each tile should prominently show the requested blouse design; use a front three-quarter view and include a small, clear back or sleeve-detail inset when it helps show the construction.",
                    "Use a polished warm-studio fashion-photo look. Keep the same adult woman, saree context, and blouse material palette consistent throughout the board. Do not add other designs, extra people, logos, watermarks, or unrelated text.",
                ]
            )
        else:
            parts.extend(
                [
                    "Create exactly one square Indian blouse design board: one output image divided into a clean 2 by 2 grid of four photographic sub-images, with thin warm-neutral gutters and no text.",
                    (
                        f"Preserve useful fabric, colour, pattern, construction, border, embroidery, and drape details from the {blouse_reference_description}."
                        if blouse_reference_roles
                        else "Use the written design request and selected options to create a cohesive Indian blouse material palette and construction."
                    ),
                    "Every sub-image must show exactly the same completed blouse worn with a complementary saree: top-left is a waist-up front three-quarter view; top-right is a clear back view showing the closure and back-neck design; bottom-left is a side view showing the sleeve and fit; bottom-right is a close-up of the neckline, sleeve cuff, embroidery, or other construction detail.",
                    "Use a polished warm-studio fashion-photo style. Do not create different blouse alternatives, a mood board, captions, labels, a brand logo, watermark, or extra people.",
                ]
            )
        parts.append(blouse_reference_context)
        if use_saved_person_photo:
            parts.append(
                "A saved customer profile photo is also supplied. Preserve that adult customer's visible "
                "identity, facial features, hair, skin tone, and expression. Use it only as the person in "
                "each design-board photo where her face is visible; do not transfer styling or accessories "
                "from the garment references."
            )
        else:
            parts.append(
                "No saved customer close-up photo is available. Use one generic adult Indian female fashion "
                "model only; do not resemble or imply any real person."
            )
    elif category == "LEHENGA":
        parts.extend(
            [
                "Create exactly one realistic, product-only Indian women's apparel design.",
                "Show the garment alone, centered on a clean neutral studio background.",
                "Do not include a person, mannequin, model, body part, jewellery, text, brand logo, collage, or watermark.",
                "Preserve useful fabric, colour, pattern, construction, border, embroidery, and drape details from the supplied references.",
                "A lehenga inspiration photo may be supplied. When present, use it only for lehenga silhouette, "
                "panels, embroidery placement, and colour context. Return a lehenga set product image without a person.",
            ]
        )
    if clean_prompt:
        parts.append(f"Design request: {clean_prompt}")
    if effective_customization:
        requested = "; ".join(
            f"{key.replace('_', ' ')}: {value.strip()}"
            for key, value in sorted(effective_customization.items())
            if value.strip()
        )
        if requested:
            parts.append(
                f"Apply these requested customizations when they do not conflict with the references: {requested}."
            )
    return " ".join(parts)


class ConsumerDesignService:
    def __init__(
        self,
        engine: Engine,
        media: PostgresMediaRuntime,
        generator: DesignGenerator,
        retention: RetentionService,
        *,
        profiles: PersonProfileService | None = None,
        consents: ConsentService | None = None,
        enforce_free_allowance: bool = True,
    ) -> None:
        self.engine = engine
        self.media = media
        self.generator = generator
        self.retention = retention
        self.profiles = profiles
        self.consents = consents
        self.enforce_free_allowance = enforce_free_allowance

    def ensure_tenant_access(
        self, *, principal_id: UUID, account_id: UUID, tenant_id: UUID
    ) -> None:
        with self.engine.connect() as connection:
            try:
                scope = require_tenant_scope(connection, principal_id, tenant_id)
            except TenantScopeError:
                raise ConsumerDesignError(
                    "DESIGN_UNAVAILABLE", "Designs are unavailable for this boutique."
                ) from None
        if scope.account_id != account_id:
            raise ConsumerDesignError(
                "DESIGN_UNAVAILABLE", "Designs are unavailable for this boutique."
            )

    def allowance(
        self,
        account_id: UUID,
        *,
        category: DesignCategory | None = None,
        reference_count: int | None = None,
        now: datetime | None = None,
    ) -> DesignAllowance:
        required_credits = self._credit_cost(category, reference_count)
        if not self.enforce_free_allowance:
            return DesignAllowance(required_credits, None, None, None, True, True)
        current = now or datetime.now(UTC)
        with self.engine.connect() as connection:
            grant = (
                connection.execute(
                    text(
                        """SELECT grant_limit, successful_generations
                       FROM consumer_free_tryon_grants WHERE account_id=:account"""
                    ),
                    {"account": account_id},
                )
                .mappings()
                .one_or_none()
            )
            price = connection.execute(
                text(
                    """SELECT tokens_per_tryon FROM retail_tryon_prices
                       WHERE effective_from <= :now
                         AND (effective_until IS NULL OR effective_until > :now)
                       ORDER BY effective_from DESC LIMIT 1"""
                ),
                {"now": current},
            ).scalar_one_or_none()
            paid = 0
            if price is not None:
                balances = connection.execute(
                    text(
                        """SELECT COALESCE(sum(entry.amount), 0) AS balance
                           FROM wallet_buckets bucket
                           LEFT JOIN ledger_entries entry
                             ON entry.bucket_id=bucket.bucket_id AND entry.account_id=bucket.account_id
                           WHERE bucket.account_id=:account
                             AND (bucket.expires_at IS NULL OR bucket.expires_at > :now)
                           GROUP BY bucket.bucket_id"""
                    ),
                    {"account": account_id, "now": current},
                ).scalars()
                paid = sum(max(int(balance), 0) // int(price) for balance in balances)
        free = (
            max(int(grant["grant_limit"]) - int(grant["successful_generations"]), 0)
            if grant is not None
            else 3
        )
        available = free + paid
        return DesignAllowance(
            required_credits, available, free, paid, available >= required_credits, False
        )

    def create(
        self,
        *,
        account_id: UUID,
        principal_id: UUID,
        tenant_id: UUID | None = None,
        category: DesignCategory,
        prompt: str,
        customization: dict[str, str],
        reference_asset_ids: list[UUID],
        idempotency_key: str,
        design_mode: DesignMode = "STANDARD",
        reference_roles: list[DesignReferenceRole] | None = None,
        name: str = "",
    ) -> dict[str, object]:
        if tenant_id is not None:
            self.ensure_tenant_access(
                principal_id=principal_id, account_id=account_id, tenant_id=tenant_id
            )
        key = idempotency_key.strip()
        if not key or len(key) > 100:
            raise ConsumerDesignError(
                "INVALID_IDEMPOTENCY_KEY", "A valid design request key is required."
            )
        roles = self._validate_references(category, reference_asset_ids, reference_roles)
        compile_design_prompt(
            category,
            prompt,
            customization,
            design_mode=design_mode,
            reference_roles=roles if category == "BLOUSE" else None,
        )
        credit_cost = self._credit_cost(category, len(reference_asset_ids))
        early_allowance = self.allowance(
            account_id, category=category, reference_count=len(reference_asset_ids)
        )
        if not early_allowance.can_generate:
            raise ConsumerDesignError("DESIGN_CREDITS_REQUIRED", early_allowance.notice)

        design_id = uuid4()
        clean_name = name.strip() or f"{category.title()} design"
        with self.engine.begin() as connection:
            existing = (
                connection.execute(
                    text(
                        """SELECT * FROM consumer_designs
                       WHERE account_id=:account AND idempotency_key=:key
                         AND tenant_id IS NOT DISTINCT FROM :tenant"""
                    ),
                    {"account": account_id, "key": key, "tenant": tenant_id},
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                return self._json(existing)
            connection.execute(
                text(
                    """INSERT INTO consumer_designs
                       (design_id, account_id, tenant_id, principal_id, category, name, prompt, customization,
                        reference_asset_ids, status, idempotency_key, expires_at)
                       VALUES (:id,:account,:tenant,:principal,:category,:name,:prompt,CAST(:customization AS jsonb),
                               CAST(:references AS jsonb),'GENERATING',:key,now() + interval '365 days')"""
                ),
                {
                    "id": design_id,
                    "account": account_id,
                    "tenant": tenant_id,
                    "principal": principal_id,
                    "category": category,
                    "name": clean_name,
                    "prompt": prompt.strip(),
                    "customization": json.dumps(customization),
                    "references": json.dumps([str(item) for item in reference_asset_ids]),
                    "key": key,
                },
            )

        stored_asset_id: UUID | None = None
        try:
            labels = {
                "BLOUSE": tuple(role.lower() for role in roles),
                "LEHENGA": ("lehenga",),
            }[category]
            references = [
                (label, *self.media.read_owned(asset_id, account_id))
                for label, asset_id in zip(labels, reference_asset_ids, strict=True)
            ]
            person_reference = self._saved_person_reference(
                account_id=account_id, principal_id=principal_id, category=category
            )
            if person_reference is not None:
                references.insert(0, person_reference)
            compiled_prompt = compile_design_prompt(
                category,
                prompt,
                customization,
                design_mode=design_mode,
                use_saved_person_photo=person_reference is not None,
                reference_roles=roles if category == "BLOUSE" else None,
            )
            safety_identifier = hashlib.sha256(str(account_id).encode()).hexdigest()
            generated = self.generator.generate(
                prompt=compiled_prompt,
                references=references,
                safety_identifier=safety_identifier,
                size="1536x1024" if design_mode == "BLOUSE_VARIETIES" else "1024x1024",
            )
            stored = self.media.store_design_result(
                account_id, generated.content, generated.mime_type
            )
            stored_asset_id = stored.asset_id
            with self.engine.begin() as connection:
                credits = self._consume_credits(
                    connection,
                    account_id=account_id,
                    principal_id=principal_id,
                    design_id=design_id,
                    credit_cost=credit_cost,
                )
                row = (
                    connection.execute(
                        text(
                            """UPDATE consumer_designs
                           SET status='READY', result_asset_id=:asset, provider=:provider, model=:model,
                               provider_request_id=:request_id, provider_usage=CAST(:usage AS jsonb),
                               free_credits_used=:free, paid_credits_used=:paid,
                               token_cost=:tokens, updated_at=now()
                           WHERE design_id=:id AND account_id=:account AND status='GENERATING'
                           RETURNING *"""
                        ),
                        {
                            "asset": stored.asset_id,
                            "provider": generated.provider,
                            "model": generated.model,
                            "request_id": generated.provider_request_id,
                            "usage": json.dumps(generated.usage or {}),
                            "free": credits[0],
                            "paid": credits[1],
                            "tokens": credits[2],
                            "id": design_id,
                            "account": account_id,
                        },
                    )
                    .mappings()
                    .one()
                )
            return self._json(row)
        except ConsumerDesignError as error:
            self._request_asset_deletion(stored_asset_id, account_id)
            self._mark_failed(design_id, account_id, error.code)
            raise
        except ProviderError as error:
            logger.warning(
                "Consumer design provider failed design_id=%s provider_code=%s",
                design_id,
                error.code,
            )
            self._request_asset_deletion(stored_asset_id, account_id)
            self._mark_failed(design_id, account_id, error.code)
            raise ConsumerDesignError(
                "DESIGN_GENERATION_FAILED", "The design could not be created. Try again."
            ) from None
        except Exception:
            logger.exception("Consumer design failed unexpectedly design_id=%s", design_id)
            self._request_asset_deletion(stored_asset_id, account_id)
            self._mark_failed(design_id, account_id, "DESIGN_GENERATION_FAILED")
            raise ConsumerDesignError(
                "DESIGN_GENERATION_FAILED", "The design could not be created. Try again."
            ) from None

    def _saved_person_reference(
        self,
        *,
        account_id: UUID,
        principal_id: UUID,
        category: DesignCategory,
    ) -> tuple[str, bytes, str] | None:
        """Return a consented profile photo for a blouse presentation."""
        if category != "BLOUSE" or self.profiles is None or self.consents is None:
            return None
        try:
            profile = self.profiles.require(account_id)
            if profile.principal_id != principal_id:
                return None
            person_photo = next(
                (
                    image
                    for photo_type in ("CLOSE_UP", "FULL_BODY")
                    for image in profile.images
                    if image.photo_type == photo_type
                ),
                None,
            )
            if person_photo is None:
                return None
            self.consents.require_current(
                account_id=account_id,
                actor_principal_id=principal_id,
                asset_id=person_photo.asset_id,
                purpose="TRY_ON",
            )
            return ("customer-profile-photo", *self.media.read_owned(person_photo.asset_id, account_id))
        except (ProfileError, ConsentError):
            return None

    def list(
        self,
        account_id: UUID,
        *,
        page: int = 1,
        page_size: int = 12,
        tenant_id: UUID | None = None,
    ) -> dict[str, object]:
        if page < 1 or not 1 <= page_size <= 50:
            raise ConsumerDesignError("INVALID_DESIGN_PAGE", "Invalid design page.")
        offset = (page - 1) * page_size
        with self.engine.connect() as connection:
            count = int(
                connection.execute(
                    text(
                        "SELECT count(*) FROM consumer_designs WHERE account_id=:account"
                        " AND status='READY' AND tenant_id IS NOT DISTINCT FROM :tenant"
                    ),
                    {"account": account_id, "tenant": tenant_id},
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    text(
                        """SELECT * FROM consumer_designs
                        WHERE account_id=:account AND status='READY'
                          AND tenant_id IS NOT DISTINCT FROM :tenant
                        ORDER BY created_at DESC, design_id DESC LIMIT :limit OFFSET :offset"""
                    ),
                    {
                        "account": account_id,
                        "tenant": tenant_id,
                        "limit": page_size,
                        "offset": offset,
                    },
                )
                .mappings()
                .all()
            )
        return {
            "items": [self._json(row) for row in rows],
            "page": page,
            "page_size": page_size,
            "has_next": offset + len(rows) < count,
            "saved_design_count": count,
            "retention_days": 365,
        }

    def delete(self, account_id: UUID, design_id: UUID, *, tenant_id: UUID | None = None) -> None:
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    text(
                        """UPDATE consumer_designs SET status='DELETED', updated_at=now()
                       WHERE design_id=:design AND account_id=:account AND status <> 'DELETED'
                         AND tenant_id IS NOT DISTINCT FROM :tenant
                       RETURNING result_asset_id, reference_asset_ids"""
                    ),
                    {"design": design_id, "account": account_id, "tenant": tenant_id},
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise ConsumerDesignError("DESIGN_UNAVAILABLE", "Design is unavailable.")
        self._request_asset_deletion(row["result_asset_id"], account_id)
        for asset_id in (UUID(value) for value in row["reference_asset_ids"]):
            with self.engine.connect() as connection:
                still_used = connection.execute(
                    text(
                        """SELECT EXISTS(
                               SELECT 1 FROM consumer_designs
                               WHERE account_id=:account AND status <> 'DELETED'
                                 AND reference_asset_ids ? :asset
                           )"""
                    ),
                    {"account": account_id, "asset": str(asset_id)},
                ).scalar_one()
            if not still_used:
                self._request_asset_deletion(asset_id, account_id)

    @staticmethod
    def _validate_references(
        category: DesignCategory,
        asset_ids: list[UUID],
        reference_roles: list[DesignReferenceRole] | None = None,
    ) -> list[DesignReferenceRole]:
        if category == "LEHENGA" and len(asset_ids) <= 1:
            return ["SAREE"] if asset_ids else []
        if category == "BLOUSE" and not asset_ids:
            return []
        if category == "BLOUSE" and len(asset_ids) in {1, 2}:
            roles = list(reference_roles or (["SAREE", "BLOUSE"][: len(asset_ids)]))
            if len(roles) == len(asset_ids) and (
                len(roles) == 1
                or set(roles) in ({"SAREE", "BLOUSE"}, {"CLOTH", "BLOUSE"})
            ):
                return roles
        expected_references = 1
        if len(asset_ids) != expected_references:
            description = {
                "BLOUSE": "at least one saree or blouse photo, and optionally both",
                "LEHENGA": "at most one lehenga inspiration photo, or use the colour choices without a photo",
            }[category]
            raise ConsumerDesignError(
                f"{category}_REFERENCES_REQUIRED",
                f"Upload {description} to create this design.",
            )
        raise ConsumerDesignError(
            f"{category}_REFERENCES_REQUIRED",
            "Choose a saree photo, a blouse photo, or both to create this design.",
        )

    def _consume_credits(
        self,
        connection: object,
        *,
        account_id: UUID,
        principal_id: UUID,
        design_id: UUID,
        credit_cost: int,
    ) -> tuple[int, int, int]:
        if not self.enforce_free_allowance:
            return 0, 0, 0
        connection.execute(  # type: ignore[attr-defined]
            text(
                """INSERT INTO consumer_free_tryon_grants (account_id, grant_limit)
                   VALUES (:account, 3) ON CONFLICT (account_id) DO NOTHING"""
            ),
            {"account": account_id},
        )
        grant = (
            connection.execute(  # type: ignore[attr-defined]
                text(
                    """SELECT grant_limit, successful_generations FROM consumer_free_tryon_grants
                   WHERE account_id=:account FOR UPDATE"""
                ),
                {"account": account_id},
            )
            .mappings()
            .one()
        )
        free = min(
            credit_cost,
            max(int(grant["grant_limit"]) - int(grant["successful_generations"]), 0),
        )
        paid = credit_cost - free
        price = (
            connection.execute(  # type: ignore[attr-defined]
                text(
                    """SELECT retail_price_id, tokens_per_tryon FROM retail_tryon_prices
                   WHERE effective_from <= now() AND (effective_until IS NULL OR effective_until > now())
                   ORDER BY effective_from DESC LIMIT 1"""
                )
            )
            .mappings()
            .one_or_none()
        )
        buckets: list[object] = []
        if paid:
            if price is None:
                raise ConsumerDesignError(
                    "DESIGN_CREDITS_REQUIRED",
                    f"This design needs {credit_cost} try-on credit{'s' if credit_cost != 1 else ''}. Buy more try-ons to continue.",
                )
            buckets = (
                connection.execute(  # type: ignore[attr-defined]
                    text(
                        """SELECT bucket_id, wallet_id FROM wallet_buckets
                       WHERE account_id=:account AND (expires_at IS NULL OR expires_at > now())
                       ORDER BY (bucket_type='PROMO') DESC, expires_at NULLS LAST, created_at
                       FOR UPDATE"""
                    ),
                    {"account": account_id},
                )
                .mappings()
                .all()
            )
            remaining = paid
            token_cost = int(price["tokens_per_tryon"])
            for bucket in buckets:
                balance = int(
                    connection.execute(  # type: ignore[attr-defined]
                        text(
                            "SELECT COALESCE(sum(amount),0) FROM ledger_entries WHERE account_id=:account AND bucket_id=:bucket"
                        ),
                        {"account": account_id, "bucket": bucket["bucket_id"]},
                    ).scalar_one()
                )
                usable = max(balance, 0) // token_cost
                use = min(usable, remaining)
                if use:
                    connection.execute(  # type: ignore[attr-defined]
                        text(
                            """INSERT INTO ledger_entries
                               (entry_id, account_id, wallet_id, bucket_id, entry_type, amount,
                                operation_key, performed_by_principal_id)
                               VALUES (:entry,:account,:wallet,:bucket,'DEBIT',:amount,:operation,:principal)"""
                        ),
                        {
                            "entry": uuid4(),
                            "account": account_id,
                            "wallet": bucket["wallet_id"],
                            "bucket": bucket["bucket_id"],
                            "amount": -(use * token_cost),
                            "operation": f"design:{design_id}:{remaining}",
                            "principal": principal_id,
                        },
                    )
                    remaining -= use
                if not remaining:
                    break
            if remaining:
                raise ConsumerDesignError(
                    "DESIGN_CREDITS_REQUIRED",
                    f"This design needs {credit_cost} try-on credit{'s' if credit_cost != 1 else ''}. Buy more try-ons to continue.",
                )
        if free:
            connection.execute(  # type: ignore[attr-defined]
                text(
                    """UPDATE consumer_free_tryon_grants
                       SET successful_generations=successful_generations+:used, updated_at=now()
                       WHERE account_id=:account"""
                ),
                {"account": account_id, "used": free},
            )
        return free, paid, paid * int(price["tokens_per_tryon"]) if paid and price else 0

    def _mark_failed(self, design_id: UUID, account_id: UUID, code: str) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """UPDATE consumer_designs SET status='FAILED', failure_code=:code, updated_at=now()
                       WHERE design_id=:id AND account_id=:account AND status='GENERATING'"""
                ),
                {"id": design_id, "account": account_id, "code": code[:100]},
            )

    def _request_asset_deletion(self, asset_id: UUID | None, account_id: UUID) -> None:
        if asset_id is None:
            return
        try:
            self.retention.request_delete(asset_id, account_id)
        except LifecycleError:
            pass

    @staticmethod
    def _json(row: object) -> dict[str, object]:
        value = dict(row)  # type: ignore[arg-type]
        reference_asset_ids = value["reference_asset_ids"] or []
        return {
            "design_id": value["design_id"],
            "tenant_id": value.get("tenant_id"),
            "category": value["category"],
            "name": value.get("name") or "Untitled design",
            "prompt": value["prompt"],
            "customization": value["customization"] or {},
            "reference_asset_ids": reference_asset_ids,
            "result_asset_id": value["result_asset_id"],
            "status": value["status"],
            "failure_code": value["failure_code"],
            "created_at": value["created_at"],
            "updated_at": value["updated_at"],
            "expires_at": value["expires_at"],
            "credit_cost": ConsumerDesignService._credit_cost(value["category"], len(reference_asset_ids)),
            "free_credits_used": value["free_credits_used"],
            "paid_credits_used": value["paid_credits_used"],
        }

    @staticmethod
    def _credit_cost(category: DesignCategory | None, reference_count: int | None) -> int:
        if category == "BLOUSE" and reference_count in {0, 1, 2}:
            return max(reference_count, 1)
        return DESIGN_CREDIT_COST
