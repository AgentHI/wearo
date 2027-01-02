from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from apps.api.wearo_api.consumer_designs import (
    DESIGN_CREDIT_COST,
    ConsumerDesignError,
    ConsumerDesignService,
    compile_design_prompt,
)


def test_blouse_prompt_uses_saree_and_blouse_photos() -> None:
    prompt = compile_design_prompt(
        "BLOUSE",
        "A festive wedding blouse",
        {"neck": "Boat neck", "embroidery": "Zardozi"},
    )

    assert "saree and blouse references" in prompt
    assert "neck: Boat neck" in prompt
    assert "generic adult Indian female fashion model" in prompt
    assert "2 by 2 grid of four photographic sub-images" in prompt
    assert "clear back view" in prompt and "side view" in prompt


def test_blouse_prompt_preserves_a_saved_close_up_when_available() -> None:
    prompt = compile_design_prompt(
        "BLOUSE", "A festive wedding blouse", {}, use_saved_person_photo=True
    )

    assert "saved customer profile photo" in prompt
    assert "Preserve that adult customer's visible identity" in prompt


def test_blouse_design_uses_saved_full_body_when_close_up_is_missing() -> None:
    account_id = uuid4()
    principal_id = uuid4()
    asset_id = uuid4()

    class Profiles:
        def require(self, requested_account_id: object) -> object:
            assert requested_account_id == account_id
            return SimpleNamespace(
                principal_id=principal_id,
                images=(SimpleNamespace(asset_id=asset_id, photo_type="FULL_BODY"),),
            )

    class Consents:
        def require_current(self, **_: object) -> None:
            return None

    class Media:
        def read_owned(
            self, requested_asset_id: object, requested_account_id: object
        ) -> tuple[bytes, str]:
            assert requested_asset_id == asset_id
            assert requested_account_id == account_id
            return b"full-body", "image/jpeg"

    service = ConsumerDesignService.__new__(ConsumerDesignService)
    service.profiles = Profiles()
    service.consents = Consents()
    service.media = Media()

    assert service._saved_person_reference(
        account_id=account_id, principal_id=principal_id, category="BLOUSE"
    ) == ("customer-profile-photo", b"full-body", "image/jpeg")


def test_blouse_prompt_updates_to_the_uploaded_reference_role() -> None:
    saree_prompt = compile_design_prompt("BLOUSE", "", {}, reference_roles=["SAREE"])
    blouse_prompt = compile_design_prompt("BLOUSE", "", {}, reference_roles=["BLOUSE"])
    cloth_prompt = compile_design_prompt("BLOUSE", "", {}, reference_roles=["CLOTH"])

    assert "A saree photo is supplied as a reference" in saree_prompt
    assert "A blouse photo is supplied as a reference" in blouse_prompt
    assert "A blouse cloth photo is supplied as a reference" in cloth_prompt
    cloth_and_blouse_prompt = compile_design_prompt(
        "BLOUSE", "", {}, reference_roles=["CLOTH", "BLOUSE"]
    )
    assert "primary material source" in cloth_and_blouse_prompt
    assert "do not copy its colour or fabric" in cloth_and_blouse_prompt
    assert "The saree and blouse photos are supplied as references" not in saree_prompt
    assert "The saree and blouse photos are supplied as references" not in blouse_prompt


def test_blouse_prompt_supports_no_garment_photo() -> None:
    prompt = compile_design_prompt(
        "BLOUSE", "A purple blouse with gold embroidery", {}, reference_roles=[]
    )

    assert "No saree or blouse photo is supplied" in prompt
    assert "generic adult Indian female fashion model" in prompt
    assert "supplied saree and blouse references" not in prompt


def test_blouse_varieties_prompt_is_a_larger_named_six_design_board() -> None:
    prompt = compile_design_prompt(
        "BLOUSE",
        "make it bright red",
        {"neck": "Round neck", "sleeves": "Full sleeves"},
        design_mode="BLOUSE_VARIETIES",
    )

    assert "large landscape" in prompt
    assert "3 by 2 grid of six" in prompt
    assert "Classic Square Neck" in prompt
    assert "Boat Neck Teardrop Back" in prompt
    assert "caption band" in prompt
    assert "Design request: make it bright red" in prompt
    assert "neck: Round neck" in prompt
    assert "sleeves: Full sleeves" in prompt
    assert "Apply the user's design request and selected customization options" in prompt


def test_blouse_varieties_is_not_available_for_lehenga() -> None:
    with pytest.raises(ConsumerDesignError, match="blouse designs only"):
        compile_design_prompt("LEHENGA", "", {}, design_mode="BLOUSE_VARIETIES")


def test_design_prompt_is_optional_when_category_references_are_supplied() -> None:
    prompt = compile_design_prompt("BLOUSE", "   ", {"neck": "Boat neck"})

    assert "neck: Boat neck" in prompt
    assert "Design request:" not in prompt


def test_design_references_require_category_specific_photos() -> None:
    ConsumerDesignService._validate_references("BLOUSE", [uuid4()])
    ConsumerDesignService._validate_references("BLOUSE", [uuid4(), uuid4()])
    assert ConsumerDesignService._validate_references("BLOUSE", []) == []
    with pytest.raises(ConsumerDesignError, match="lehenga inspiration"):
        ConsumerDesignService._validate_references("LEHENGA", [uuid4(), uuid4()])
    ConsumerDesignService._validate_references("LEHENGA", [])


def test_saree_is_not_a_supported_design_category() -> None:
    with pytest.raises(ConsumerDesignError, match="supported apparel category"):
        compile_design_prompt("SAREE", "A wedding saree", {})  # type: ignore[arg-type]


def test_blouse_reference_validation_allows_one_photo_for_both_roles() -> None:
    asset = uuid4()
    assert ConsumerDesignService._validate_references("BLOUSE", [asset], ["BLOUSE"]) == ["BLOUSE"]
    assert ConsumerDesignService._validate_references(
        "BLOUSE", [asset, asset], ["SAREE", "BLOUSE"]
    ) == ["SAREE", "BLOUSE"]
    assert ConsumerDesignService._validate_references(
        "BLOUSE", [asset, asset], ["CLOTH", "BLOUSE"]
    ) == ["CLOTH", "BLOUSE"]


def test_blouse_credit_cost_matches_reference_count() -> None:
    assert ConsumerDesignService._credit_cost("BLOUSE", 0) == 1
    assert ConsumerDesignService._credit_cost("BLOUSE", 1) == 1
    assert ConsumerDesignService._credit_cost("BLOUSE", 2) == 2
    assert ConsumerDesignService._credit_cost("LEHENGA", 1) == DESIGN_CREDIT_COST


def test_design_migration_declares_one_year_assets_and_private_ownership() -> None:
    migration = Path(
        "apps/api/migrations/versions/20261212_0112_consumer_design_studio.py"
    ).read_text()

    assert '"consumer_designs"' in migration
    assert '"classification": "private"' in migration
    assert "DESIGN_REFERENCE" in migration and "DESIGN_RESULT" in migration
    assert "expires_at" in migration


def test_design_credit_migration_allows_variable_credit_amounts() -> None:
    migration = Path(
        "apps/api/migrations/versions/20261229_0114_consumer_design_variable_credits.py"
    ).read_text()

    assert "free_credits_used + paid_credits_used BETWEEN 0 AND 3" in migration
    assert "free_credits_used + paid_credits_used IN (0,3)" in migration


def test_business_designs_are_tenant_scoped_and_pre_catalogue_is_shared() -> None:
    migration = Path(
        "apps/api/migrations/versions/20270102_0119_business_design_tenancy.py"
    ).read_text()
    service = Path("apps/api/wearo_api/consumer_designs.py").read_text()
    api = Path("apps/api/wearo_api/http_api.py").read_text()
    catalogue = Path("blouse_catalogue/README.md").read_text()

    assert 'sa.Column("tenant_id", UUID, nullable=True)' in migration
    assert "fk_consumer_designs_tenant_account" in migration
    assert "tenant_id IS NOT DISTINCT FROM :tenant" in service
    assert '"/api/v1/business/tenants/{tenant_id}/designs"' in api
    assert "tenant-scoped" in catalogue


def test_business_designs_have_a_stylist_supplied_name() -> None:
    migration = Path(
        "apps/api/migrations/versions/20270102_0120_business_design_names.py"
    ).read_text()
    service = Path("apps/api/wearo_api/consumer_designs.py").read_text()

    assert 'sa.Column("name", sa.String(160)' in migration
    assert '"name": value.get("name")' in service
    assert "clean_name = name.strip()" in service


def test_consumer_shell_wires_the_design_route_and_dynamic_blouse_credit_notice() -> None:
    source = Path("apps/web/src/consumer-app.js").read_text()

    assert 'pathname.startsWith("/app/designs")' in source
    assert "/me/design-allowance?category=" in source
    assert (
        "Blouse designs use 1 credit without a photo or with one photo, "
        "or 2 credits with both photos"
        in source
    )
    assert 'const creditCost = () => category.value === "BLOUSE"' in source
    assert "const canUseAction = category.value === \"BLOUSE\"" in source
    assert "reference_roles: selected.map(({ role }) => role)" in source
    assert 'design_mode: designMode' in source
    assert "Saree photo" in source and "Lehenga photo" in source
    assert "lehenga_colour" in source and "dupatta_colour" in source
    assert "design_asset" in source and "Preparing your saved design for try-on" in source
