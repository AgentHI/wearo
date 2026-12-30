import pytest

from apps.api.wearo_api.tryon_options import TRY_ON_OPTIONS_BY_KEY, validate_try_on_input


def test_saree_slots_accept_main_image_and_optional_blouse_and_pallu() -> None:
    assert validate_try_on_input(
        gender="female",
        tryon_type="SAREE_OUTFIT",
        item_roles=("saree", "blouse", "pallu"),
    ) == ("saree", "blouse", "pallu")


def test_saree_slots_keep_pallu_role_when_optional_blouse_is_removed() -> None:
    assert validate_try_on_input(
        gender="female",
        tryon_type="SAREE_OUTFIT",
        item_roles=("saree", "pallu"),
    ) == ("saree", "pallu")


def test_gender_rejects_incompatible_outfit_type() -> None:
    with pytest.raises(ValueError, match="not available"):
        validate_try_on_input(
            gender="male",
            tryon_type="SAREE_OUTFIT",
            item_roles=("saree",),
        )


def test_optional_slots_cannot_be_uploaded_before_the_required_main_slot() -> None:
    with pytest.raises(ValueError, match="displayed slot order"):
        validate_try_on_input(
            gender="female",
            tryon_type="SAREE_OUTFIT",
            item_roles=("blouse",),
        )


def test_wedding_try_on_options_have_gender_specific_slots() -> None:
    assert TRY_ON_OPTIONS_BY_KEY["SHERWANI_PAJAMA"].genders == ("male",)
    assert tuple(slot.key for slot in TRY_ON_OPTIONS_BY_KEY["SHERWANI_PAJAMA"].slots) == (
        "sherwani",
        "pajama",
        "stole",
    )
    assert TRY_ON_OPTIONS_BY_KEY["LEHENGA_OUTFIT"].genders == ("female",)
    assert tuple(slot.key for slot in TRY_ON_OPTIONS_BY_KEY["LEHENGA_OUTFIT"].slots) == (
        "lehenga",
        "choli",
        "dupatta",
    )


def test_wedding_try_on_input_accepts_optional_components() -> None:
    assert validate_try_on_input(
        gender="female",
        tryon_type="LEHENGA_OUTFIT",
        item_roles=("lehenga", "dupatta"),
    ) == ("lehenga", "dupatta")
