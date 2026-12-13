from pathlib import Path
from uuid import uuid4

import pytest

from apps.api.wearo_api.consumer_designs import (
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
        "BLOUSE", "A festive wedding blouse", {}, use_saved_close_up=True
    )

    assert "saved customer close-up photo" in prompt
    assert "Preserve that adult customer's visible identity" in prompt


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
    assert "make it bright red" not in prompt
    assert "Round neck" not in prompt


def test_blouse_varieties_is_not_available_for_lehenga() -> None:
    with pytest.raises(ConsumerDesignError, match="blouse designs only"):
        compile_design_prompt("LEHENGA", "", {}, design_mode="BLOUSE_VARIETIES")


def test_design_prompt_is_optional_when_category_references_are_supplied() -> None:
    prompt = compile_design_prompt("BLOUSE", "   ", {"neck": "Boat neck"})

    assert "neck: Boat neck" in prompt
    assert "Design request:" not in prompt


def test_design_references_require_category_specific_photos() -> None:
    with pytest.raises(ConsumerDesignError, match="saree and blouse"):
        ConsumerDesignService._validate_references("BLOUSE", [uuid4()])
    with pytest.raises(ConsumerDesignError, match="lehenga inspiration"):
        ConsumerDesignService._validate_references("LEHENGA", [uuid4(), uuid4()])
    ConsumerDesignService._validate_references("LEHENGA", [])


def test_saree_is_not_a_supported_design_category() -> None:
    with pytest.raises(ConsumerDesignError, match="supported apparel category"):
        compile_design_prompt("SAREE", "A wedding saree", {})  # type: ignore[arg-type]


def test_blouse_reference_validation_allows_one_photo_for_both_roles() -> None:
    asset = uuid4()
    ConsumerDesignService._validate_references("BLOUSE", [asset, asset])


def test_design_migration_declares_one_year_assets_and_private_ownership() -> None:
    migration = Path(
        "apps/api/migrations/versions/20261212_0112_consumer_design_studio.py"
    ).read_text()

    assert '"consumer_designs"' in migration
    assert '"classification": "private"' in migration
    assert "DESIGN_REFERENCE" in migration and "DESIGN_RESULT" in migration
    assert "expires_at" in migration


def test_consumer_shell_wires_the_design_route_and_three_credit_notice() -> None:
    source = Path("apps/web/src/consumer-app.js").read_text()

    assert 'pathname.startsWith("/app/designs")' in source
    assert '"/me/design-allowance"' in source
    assert "Create design · 3 credits" in source
    assert "Explore all blouse varieties · 3 credits" in source
    assert 'design_mode: designMode' in source
    assert "Saree photo" in source and "Lehenga photo" in source
    assert "lehenga_colour" in source and "dupatta_colour" in source
    assert "design_asset" in source and "Preparing your saved design for try-on" in source
