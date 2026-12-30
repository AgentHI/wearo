from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

TryOnGender = Literal["male", "female"]


@dataclass(frozen=True)
class TryOnSlot:
    key: str
    label: str
    required: bool = False


@dataclass(frozen=True)
class TryOnOption:
    key: str
    label: str
    genders: tuple[TryOnGender, ...]
    slots: tuple[TryOnSlot, ...]


TRY_ON_OPTIONS: tuple[TryOnOption, ...] = (
    TryOnOption(
        "SINGLE_GARMENT",
        "Single garment",
        ("male", "female"),
        (TryOnSlot("main", "Main garment", True),),
    ),
    TryOnOption(
        "SAREE_OUTFIT",
        "Saree outfit",
        ("female",),
        (
            TryOnSlot("saree", "Saree", True),
            TryOnSlot("blouse", "Blouse"),
            TryOnSlot("pallu", "Pallu"),
        ),
    ),
    TryOnOption(
        "TOP_BOTTOM",
        "Top and bottom",
        ("female",),
        (TryOnSlot("top", "Top", True), TryOnSlot("bottom", "Skirt or pants")),
    ),
    TryOnOption(
        "SHIRT_PANTS",
        "Shirt and pants",
        ("male",),
        (TryOnSlot("shirt", "Shirt", True), TryOnSlot("pants", "Pants")),
    ),
    TryOnOption(
        "KURTA_BOTTOM",
        "Kurta and bottom",
        ("male",),
        (TryOnSlot("kurta", "Kurta", True), TryOnSlot("bottom", "Bottom")),
    ),
    TryOnOption(
        "KURTA_PAJAMA",
        "Kurta and pajama",
        ("male",),
        (TryOnSlot("kurta", "Kurta", True), TryOnSlot("pajama", "Pajama")),
    ),
    TryOnOption(
        "SHERWANI_PAJAMA",
        "Sherwani wedding outfit",
        ("male",),
        (
            TryOnSlot("sherwani", "Sherwani", True),
            TryOnSlot("pajama", "Pajama"),
            TryOnSlot("stole", "Stole"),
        ),
    ),
    TryOnOption(
        "JACKET_TROUSERS",
        "Jacket and trousers",
        ("male", "female"),
        (TryOnSlot("jacket", "Jacket", True), TryOnSlot("trousers", "Trousers")),
    ),
    TryOnOption(
        "LEHENGA_OUTFIT",
        "Lehenga outfit",
        ("female",),
        (
            TryOnSlot("lehenga", "Lehenga", True),
            TryOnSlot("choli", "Blouse / choli"),
            TryOnSlot("dupatta", "Dupatta"),
        ),
    ),
    TryOnOption(
        "SALWAR_SUIT",
        "Salwar suit",
        ("female",),
        (
            TryOnSlot("kameez", "Kurta / kameez", True),
            TryOnSlot("salwar", "Salwar"),
            TryOnSlot("dupatta", "Dupatta"),
        ),
    ),
    TryOnOption(
        "DRESS",
        "Dress",
        ("female",),
        (TryOnSlot("dress", "Dress", True),),
    ),
    TryOnOption(
        "JEWELLERY",
        "Jewellery",
        ("male", "female"),
        (TryOnSlot("jewellery", "Jewellery", True),),
    ),
)

TRY_ON_OPTIONS_BY_KEY = {option.key: option for option in TRY_ON_OPTIONS}


def validate_try_on_input(
    *,
    gender: TryOnGender | None,
    tryon_type: str,
    item_roles: tuple[str, ...],
) -> tuple[str, ...]:
    option = TRY_ON_OPTIONS_BY_KEY.get(tryon_type)
    if option is None:
        raise ValueError("Choose a supported try-on type.")
    if gender is not None and gender not in option.genders:
        raise ValueError("That try-on type is not available for the selected gender.")
    if not 1 <= len(item_roles) <= len(option.slots):
        raise ValueError("Upload the main image and any optional images for this try-on.")
    available_roles = {slot.key for slot in option.slots}
    if len(set(item_roles)) != len(item_roles) or any(
        role not in available_roles for role in item_roles
    ):
        raise ValueError("Upload clothing images in the displayed slot order.")
    required_roles = {slot.key for slot in option.slots if slot.required}
    if not required_roles.issubset(item_roles):
        raise ValueError("Upload clothing images in the displayed slot order.")
    expected_roles = tuple(slot.key for slot in option.slots if slot.key in item_roles)
    if item_roles != expected_roles:
        raise ValueError("Upload clothing images in the displayed slot order.")
    return item_roles
