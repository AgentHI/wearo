from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CATALOGUE_VERSION = "wearo-blouse-precatalogue-v7"
DEFAULT_FINISH = "PLAIN"


@dataclass(frozen=True)
class DesignLane:
    key: str
    label: str
    count: int
    silhouettes: tuple[str, ...]
    necklines: tuple[str, ...]
    sleeves: tuple[str, ...]
    backs: tuple[str, ...]
    finishes: tuple[str, ...]
    fabrics: tuple[str, ...]
    palette_ids: tuple[str, ...]


NECKLINES: dict[str, str] = {
    "ROUND": "Round neck",
    "U": "U neck",
    "V": "V neck",
    "SQUARE": "Square neck",
    "SWEETHEART": "Sweetheart neck",
    "BOAT": "Boat neck",
    "HIGH": "High neck",
    "COLLAR": "Collar neck",
    "HALTER": "Halter neck",
    "OFF_SHOULDER": "Off-shoulder neck",
    "SCOOP": "Scoop neck",
    "KEYHOLE": "Keyhole neck",
    "ONE_SHOULDER": "One-shoulder neck",
    "NOTCH": "Notch neck",
}

SLEEVES: dict[str, str] = {
    "SLEEVELESS": "Sleeveless",
    "CAP": "Cap sleeves",
    "SHORT": "Short sleeves",
    "ELBOW": "Elbow sleeves",
    "THREE_QUARTER": "Three-quarter sleeves",
    "FULL": "Full sleeves",
    "PUFF": "Puff sleeves",
    "BELL": "Bell sleeves",
    "SHEER": "Sheer sleeves",
    "COLD_SHOULDER": "Cold-shoulder sleeves",
    "BISHOP": "Bishop sleeves",
    "FLUTTER": "Flutter sleeves",
    "KIMONO": "Kimono sleeves",
    "RAGLAN": "Raglan sleeves",
    "LANTERN": "Lantern sleeves",
}

BACKS: dict[str, str] = {
    "CLOSED": "Closed back",
    "KEYHOLE": "Keyhole back",
    "DEEP_U": "Deep U back",
    "DEEP_V": "Deep V back",
    "DORI": "Dori tie-up back",
    "POTLI": "Potli-button back",
    "CUTOUT": "Cut-out back",
    "ILLUSION": "Illusion back",
    "CRISS_CROSS": "Criss-cross back",
    "CAPE": "Cape back",
    "LOW_SCOOP": "Low scoop back",
    "TIE_STRAP": "Tie-strap back",
    "BUTTON_PLACKET": "Button-placket back",
    "COWL": "Cowl back",
    "LACE_UP": "Lace-up back",
    "TWISTED": "Twisted back",
}

FINISHES: dict[str, str] = {
    "PLAIN": "Plain solid fabric",
    "PLAIN_PIPING": "Plain with contrast piping",
    "PRINTED": "Printed motif",
    "BROCADE": "Brocade texture",
    "ZARI": "Zari work",
    "ZARDOZI": "Zardozi work",
    "AARI_MAGGAM": "Aari and maggam work",
    "THREAD": "Thread embroidery",
    "SEQUIN": "Sequin work",
    "MIRROR": "Mirror work",
    "PEARL_BEAD": "Pearl and bead work",
    "TEMPLE": "Temple motif embroidery",
    "LACE_APPLIQUE": "Lace and appliqué",
}

FINISH_SEQUENCE = tuple(
    sorted(
        ("PLAIN", "THREAD", "ZARDOZI", "SEQUIN", "MIRROR", "PEARL_BEAD", "LACE_APPLIQUE"),
        key=lambda finish: hashlib.sha256(
            f"wearo-finish-seed-20270102:{finish}".encode()
        ).hexdigest(),
    )
)

SILHOUETTES: dict[str, str] = {
    "CLASSIC_FITTED": "Classic fitted blouse",
    "PRINCESS_SEAM": "Princess-seam blouse",
    "PANELLED": "Panelled blouse",
    "PEPLUM": "Peplum blouse",
    "CORSET_BUSTIER": "Corset-inspired blouse",
    "JACKET_OVERLAY": "Jacket-overlay blouse",
    "CROPPED_BUSTIER": "Cropped bustier blouse",
    "EMPIRE_WAIST": "Empire-waist blouse",
    "ASYMMETRIC": "Asymmetric blouse",
    "SHIRT_STYLE": "Shirt-style blouse",
    "YOKE_PANELLED": "Yoke-panelled blouse",
    "BOLERO_OVERLAY": "Bolero-overlay blouse",
}

EXPECTED_CATALOGUE_SIZE = len(SILHOUETTES) * len(NECKLINES) * len(SLEEVES) * len(BACKS)

PALETTES: dict[str, dict[str, str]] = {
    "IVORY_ANTIQUE_GOLD": {
        "label": "Ivory and antique gold",
        "cloth_primary": "ivory",
        "cloth_secondary": "warm cream",
        "cloth_accent": "antique gold",
        "thread_contrast": "antique gold",
        "metallic": "antique gold",
    },
    "RUBY_ANTIQUE_GOLD": {
        "label": "Ruby and antique gold",
        "cloth_primary": "ruby red",
        "cloth_secondary": "deep maroon",
        "cloth_accent": "antique gold",
        "thread_contrast": "antique gold",
        "metallic": "antique gold",
    },
    "EMERALD_ANTIQUE_GOLD": {
        "label": "Emerald and antique gold",
        "cloth_primary": "emerald green",
        "cloth_secondary": "deep bottle green",
        "cloth_accent": "antique gold",
        "thread_contrast": "antique gold",
        "metallic": "antique gold",
    },
    "DEEP_PLUM_ROSE_GOLD": {
        "label": "Deep plum and rose gold",
        "cloth_primary": "deep plum",
        "cloth_secondary": "aubergine",
        "cloth_accent": "rose gold",
        "thread_contrast": "blush pink",
        "metallic": "rose gold",
    },
    "MIDNIGHT_NAVY_SILVER": {
        "label": "Midnight navy and silver",
        "cloth_primary": "midnight navy",
        "cloth_secondary": "ink blue",
        "cloth_accent": "silver",
        "thread_contrast": "ice blue",
        "metallic": "silver",
    },
    "WINE_CHAMPAGNE": {
        "label": "Wine and champagne",
        "cloth_primary": "wine",
        "cloth_secondary": "burgundy",
        "cloth_accent": "champagne",
        "thread_contrast": "champagne",
        "metallic": "champagne gold",
    },
    "RANI_ANTIQUE_GOLD": {
        "label": "Rani pink and antique gold",
        "cloth_primary": "rani pink",
        "cloth_secondary": "deep magenta",
        "cloth_accent": "antique gold",
        "thread_contrast": "soft pink",
        "metallic": "antique gold",
    },
    "PEACOCK_TEAL_GOLD": {
        "label": "Peacock teal and gold",
        "cloth_primary": "peacock teal",
        "cloth_secondary": "deep turquoise",
        "cloth_accent": "gold",
        "thread_contrast": "sea green",
        "metallic": "gold",
    },
    "TERRACOTTA_IVORY": {
        "label": "Terracotta and ivory",
        "cloth_primary": "terracotta",
        "cloth_secondary": "burnt sienna",
        "cloth_accent": "ivory",
        "thread_contrast": "ivory",
        "metallic": "matte gold",
    },
    "SAGE_CHAMPAGNE": {
        "label": "Sage and champagne",
        "cloth_primary": "sage green",
        "cloth_secondary": "olive mist",
        "cloth_accent": "champagne",
        "thread_contrast": "soft gold",
        "metallic": "champagne gold",
    },
    "BLACK_ANTIQUE_GOLD": {
        "label": "Black and antique gold",
        "cloth_primary": "black",
        "cloth_secondary": "charcoal",
        "cloth_accent": "antique gold",
        "thread_contrast": "antique gold",
        "metallic": "antique gold",
    },
    "POWDER_BLUE_PEARL": {
        "label": "Powder blue and pearl",
        "cloth_primary": "powder blue",
        "cloth_secondary": "mist blue",
        "cloth_accent": "pearl white",
        "thread_contrast": "pearl white",
        "metallic": "pearl silver",
    },
    "COBALT_SAPPHIRE": {
        "label": "Cobalt blue and sapphire",
        "cloth_primary": "cobalt blue",
        "cloth_secondary": "royal blue",
        "cloth_accent": "sapphire",
        "thread_contrast": "ice blue",
        "metallic": "silver",
    },
    "MUSTARD_COPPER": {
        "label": "Mustard and copper",
        "cloth_primary": "mustard yellow",
        "cloth_secondary": "olive brown",
        "cloth_accent": "copper",
        "thread_contrast": "burnt orange",
        "metallic": "copper",
    },
    "CORAL_FUCHSIA": {
        "label": "Coral and fuchsia",
        "cloth_primary": "coral",
        "cloth_secondary": "fuchsia",
        "cloth_accent": "rose gold",
        "thread_contrast": "blush pink",
        "metallic": "rose gold",
    },
    "LAVENDER_SILVER": {
        "label": "Lavender and silver",
        "cloth_primary": "lavender",
        "cloth_secondary": "lilac",
        "cloth_accent": "silver",
        "thread_contrast": "pearl white",
        "metallic": "silver",
    },
    "TURQUOISE_MAGENTA": {
        "label": "Turquoise and magenta",
        "cloth_primary": "turquoise",
        "cloth_secondary": "deep magenta",
        "cloth_accent": "gold",
        "thread_contrast": "coral pink",
        "metallic": "gold",
    },
    "CHOCOLATE_COPPER": {
        "label": "Chocolate brown and copper",
        "cloth_primary": "chocolate brown",
        "cloth_secondary": "espresso",
        "cloth_accent": "copper",
        "thread_contrast": "terracotta",
        "metallic": "copper",
    },
    "PEACH_MINT": {
        "label": "Peach and mint",
        "cloth_primary": "peach",
        "cloth_secondary": "mint green",
        "cloth_accent": "champagne",
        "thread_contrast": "sage green",
        "metallic": "champagne gold",
    },
    "FOREST_COPPER": {
        "label": "Forest green and copper",
        "cloth_primary": "forest green",
        "cloth_secondary": "moss green",
        "cloth_accent": "copper",
        "thread_contrast": "warm beige",
        "metallic": "copper",
    },
    "LILAC_PLUM": {
        "label": "Lilac and plum",
        "cloth_primary": "lilac",
        "cloth_secondary": "deep plum",
        "cloth_accent": "rose gold",
        "thread_contrast": "lavender",
        "metallic": "rose gold",
    },
}

BEAUTIFUL_PALETTE_SPECS = (
    ("ROSEWOOD", "Rosewood", "rosewood"),
    ("BURGUNDY", "Burgundy", "burgundy"),
    ("CRANBERRY", "Cranberry", "cranberry red"),
    ("RUBY", "Ruby", "ruby red"),
    ("WINE", "Wine", "wine red"),
    ("CHERRY", "Cherry", "cherry red"),
    ("RASPBERRY", "Raspberry", "raspberry"),
    ("MAGENTA", "Magenta", "magenta"),
    ("FUCHSIA", "Fuchsia", "fuchsia pink"),
    ("CORAL", "Coral", "coral"),
    ("TERRACOTTA", "Terracotta", "terracotta"),
    ("BURNT_ORANGE", "Burnt orange", "burnt orange"),
    ("SAFFRON", "Saffron", "saffron yellow"),
    ("MARIGOLD", "Marigold", "marigold yellow"),
    ("MUSTARD", "Mustard", "mustard yellow"),
    ("OCHRE", "Ochre", "ochre"),
    ("CAMEL", "Camel", "camel"),
    ("CARAMEL", "Caramel", "caramel brown"),
    ("MOCHA", "Mocha", "mocha brown"),
    ("CHOCOLATE", "Chocolate", "chocolate brown"),
    ("COPPER", "Copper", "copper"),
    ("BRONZE", "Bronze", "bronze"),
    ("ANTIQUE_GOLD", "Antique gold", "antique gold"),
    ("CHAMPAGNE", "Champagne", "champagne"),
    ("IVORY", "Ivory", "ivory"),
    ("PEARL", "Pearl", "pearl white"),
    ("BLUSH", "Blush", "blush pink"),
    ("DUSTY_ROSE", "Dusty rose", "dusty rose"),
    ("MAUVE", "Mauve", "mauve"),
    ("LILAC", "Lilac", "lilac"),
    ("LAVENDER", "Lavender", "lavender"),
    ("AMETHYST", "Amethyst", "amethyst purple"),
    ("PLUM", "Plum", "deep plum"),
    ("AUBERGINE", "Aubergine", "aubergine"),
    ("INDIGO", "Indigo", "indigo blue"),
    ("COBALT", "Cobalt", "cobalt blue"),
    ("SAPPHIRE", "Sapphire", "sapphire blue"),
    ("NAVY", "Navy", "navy blue"),
    ("MIDNIGHT", "Midnight", "midnight blue"),
    ("PEACOCK_TEAL", "Peacock teal", "peacock teal"),
    ("TEAL", "Teal", "teal"),
    ("TURQUOISE", "Turquoise", "turquoise"),
    ("JADE", "Jade", "jade green"),
    ("EMERALD", "Emerald", "emerald green"),
    ("FOREST", "Forest", "forest green"),
    ("MOSS", "Moss", "moss green"),
    ("SAGE", "Sage", "sage green"),
    ("PISTACHIO", "Pistachio", "pistachio green"),
    ("MINT", "Mint", "mint green"),
    ("SEAFOAM", "Seafoam", "seafoam green"),
    ("POWDER_BLUE", "Powder blue", "powder blue"),
    ("SKY_BLUE", "Sky blue", "sky blue"),
    ("ICE_BLUE", "Ice blue", "ice blue"),
    ("SLATE", "Slate", "slate blue"),
    ("CHARCOAL", "Charcoal", "charcoal grey"),
    ("OBSIDIAN", "Obsidian", "obsidian black"),
    ("BLACK", "Black", "black"),
    ("SILVER", "Silver", "silver grey"),
    ("DOVE_GREY", "Dove grey", "dove grey"),
    ("STONE", "Stone", "stone grey"),
)

_PALETTE_ACCENTS = ("antique gold", "champagne gold", "rose gold", "soft silver")
_PALETTE_METALLICS = ("antique gold", "champagne gold", "rose gold", "silver")
_PALETTE_THREADS = ("warm ivory", "soft beige", "deep charcoal", "tonal shadow")

for _index, (_palette_id, _label, _primary) in enumerate(BEAUTIFUL_PALETTE_SPECS):
    PALETTES[_palette_id] = {
        "label": _label,
        "cloth_primary": _primary,
        "cloth_secondary": _primary,
        "cloth_accent": _primary,
        "thread_contrast": _primary,
        "metallic": _PALETTE_METALLICS[_index % len(_PALETTE_METALLICS)],
    }

PALETTE_SEQUENCE = sorted(
    (_palette_id for _palette_id, _, _ in BEAUTIFUL_PALETTE_SPECS),
    key=lambda palette_id: hashlib.sha256(
        f"wearo-colour-seed-20270102:{palette_id}".encode()
    ).hexdigest(),
)

LANES: tuple[DesignLane, ...] = (
    DesignLane(
        "CLASSIC_EVERYDAY",
        "Classic and everyday",
        250,
        ("CLASSIC_FITTED", "PRINCESS_SEAM", "PANELLED", "EMPIRE_WAIST"),
        ("ROUND", "U", "V", "SQUARE", "BOAT", "HIGH", "SCOOP", "NOTCH"),
        ("CAP", "SHORT", "ELBOW", "THREE_QUARTER", "FULL", "SLEEVELESS", "FLUTTER"),
        ("CLOSED", "KEYHOLE", "POTLI", "LOW_SCOOP", "BUTTON_PLACKET"),
        ("PLAIN", "PLAIN_PIPING", "PRINTED", "THREAD", "LACE_APPLIQUE", "ZARI"),
        ("cotton", "linen", "raw silk"),
        (
            "IVORY_ANTIQUE_GOLD",
            "MIDNIGHT_NAVY_SILVER",
            "TERRACOTTA_IVORY",
            "SAGE_CHAMPAGNE",
            "BLACK_ANTIQUE_GOLD",
        ),
    ),
    DesignLane(
        "SILK_HERITAGE",
        "Silk and heritage",
        200,
        ("CLASSIC_FITTED", "PRINCESS_SEAM", "PANELLED", "YOKE_PANELLED", "SHIRT_STYLE"),
        ("ROUND", "U", "SQUARE", "BOAT", "HIGH", "COLLAR", "SCOOP", "NOTCH"),
        ("SHORT", "ELBOW", "THREE_QUARTER", "FULL", "PUFF", "BISHOP", "RAGLAN"),
        ("CLOSED", "KEYHOLE", "DORI", "POTLI", "BUTTON_PLACKET", "COWL"),
        ("PLAIN", "BROCADE", "ZARI", "TEMPLE", "AARI_MAGGAM", "THREAD", "PLAIN_PIPING"),
        ("kanjeevaram silk", "raw silk", "brocade", "handloom silk"),
        (
            "RUBY_ANTIQUE_GOLD",
            "EMERALD_ANTIQUE_GOLD",
            "PEACOCK_TEAL_GOLD",
            "IVORY_ANTIQUE_GOLD",
            "WINE_CHAMPAGNE",
        ),
    ),
    DesignLane(
        "FESTIVE_EMBROIDERED",
        "Festive and embroidered",
        220,
        ("PRINCESS_SEAM", "PANELLED", "PEPLUM", "CORSET_BUSTIER", "CROPPED_BUSTIER", "ASYMMETRIC"),
        ("U", "V", "SQUARE", "SWEETHEART", "BOAT", "HIGH", "KEYHOLE", "ONE_SHOULDER"),
        (
            "CAP",
            "SHORT",
            "ELBOW",
            "THREE_QUARTER",
            "PUFF",
            "BELL",
            "SHEER",
            "COLD_SHOULDER",
            "FLUTTER",
        ),
        ("KEYHOLE", "DEEP_U", "DORI", "CUTOUT", "ILLUSION", "POTLI", "LACE_UP", "TWISTED"),
        ("PLAIN", "PRINTED", "ZARDOZI", "AARI_MAGGAM", "THREAD", "SEQUIN", "MIRROR", "PEARL_BEAD"),
        ("raw silk", "organza", "velvet", "satin silk"),
        (
            "DEEP_PLUM_ROSE_GOLD",
            "RANI_ANTIQUE_GOLD",
            "EMERALD_ANTIQUE_GOLD",
            "WINE_CHAMPAGNE",
            "PEACOCK_TEAL_GOLD",
        ),
    ),
    DesignLane(
        "WEDDING_BRIDAL",
        "Wedding and bridal",
        180,
        (
            "PRINCESS_SEAM",
            "PANELLED",
            "CORSET_BUSTIER",
            "EMPIRE_WAIST",
            "YOKE_PANELLED",
            "CROPPED_BUSTIER",
        ),
        ("SWEETHEART", "SQUARE", "HIGH", "U", "BOAT", "COLLAR", "ONE_SHOULDER", "NOTCH"),
        ("ELBOW", "THREE_QUARTER", "FULL", "SHEER", "PUFF", "BISHOP", "LANTERN"),
        ("DEEP_U", "DEEP_V", "DORI", "ILLUSION", "KEYHOLE", "LACE_UP", "TWISTED"),
        ("PLAIN", "BROCADE", "ZARDOZI", "AARI_MAGGAM", "ZARI", "PEARL_BEAD", "SEQUIN", "TEMPLE"),
        ("bridal silk", "velvet", "brocade", "raw silk"),
        (
            "RUBY_ANTIQUE_GOLD",
            "WINE_CHAMPAGNE",
            "EMERALD_ANTIQUE_GOLD",
            "BLACK_ANTIQUE_GOLD",
            "IVORY_ANTIQUE_GOLD",
        ),
    ),
    DesignLane(
        "CONTEMPORARY_STATEMENT",
        "Contemporary and statement",
        150,
        (
            "CORSET_BUSTIER",
            "PEPLUM",
            "JACKET_OVERLAY",
            "ASYMMETRIC",
            "SHIRT_STYLE",
            "BOLERO_OVERLAY",
        ),
        (
            "V",
            "SQUARE",
            "SWEETHEART",
            "HIGH",
            "COLLAR",
            "HALTER",
            "OFF_SHOULDER",
            "ONE_SHOULDER",
            "NOTCH",
        ),
        (
            "SLEEVELESS",
            "CAP",
            "PUFF",
            "BELL",
            "SHEER",
            "COLD_SHOULDER",
            "FULL",
            "KIMONO",
            "LANTERN",
        ),
        ("DEEP_V", "CUTOUT", "ILLUSION", "CRISS_CROSS", "CAPE", "DORI", "LACE_UP", "TWISTED"),
        (
            "PLAIN",
            "PRINTED",
            "SEQUIN",
            "MIRROR",
            "PEARL_BEAD",
            "LACE_APPLIQUE",
            "PLAIN_PIPING",
            "THREAD",
        ),
        ("satin", "organza", "velvet", "crepe silk"),
        (
            "MIDNIGHT_NAVY_SILVER",
            "DEEP_PLUM_ROSE_GOLD",
            "BLACK_ANTIQUE_GOLD",
            "POWDER_BLUE_PEARL",
            "SAGE_CHAMPAGNE",
        ),
    ),
)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _stable_index(seed: str, size: int) -> int:
    digest = hashlib.sha256(seed.encode()).digest()
    return int.from_bytes(digest[:8], "big") % size


def _is_compatible(neckline: str, sleeve: str, back: str, silhouette: str) -> bool:
    if neckline == "HALTER" and sleeve not in {"SLEEVELESS", "CAP"}:
        return False
    if neckline in {"OFF_SHOULDER", "ONE_SHOULDER"} and sleeve not in {
        "SLEEVELESS",
        "CAP",
        "PUFF",
        "BELL",
        "COLD_SHOULDER",
        "FLUTTER",
    }:
        return False
    if neckline == "HIGH" and sleeve in {"PUFF", "BELL", "COLD_SHOULDER"}:
        return False
    if neckline == "BOAT" and sleeve in {"PUFF", "BELL"}:
        return False
    if neckline == "COLLAR" and silhouette not in {
        "SHIRT_STYLE",
        "JACKET_OVERLAY",
        "BOLERO_OVERLAY",
    }:
        return False
    if back == "CAPE" and silhouette not in {"JACKET_OVERLAY", "BOLERO_OVERLAY"}:
        return False
    if back == "CRISS_CROSS" and silhouette not in {
        "CORSET_BUSTIER",
        "PEPLUM",
        "JACKET_OVERLAY",
        "BOLERO_OVERLAY",
    }:
        return False
    if back == "BUTTON_PLACKET" and silhouette not in {
        "SHIRT_STYLE",
        "JACKET_OVERLAY",
        "YOKE_PANELLED",
    }:
        return False
    if sleeve == "KIMONO" and silhouette not in {
        "JACKET_OVERLAY",
        "BOLERO_OVERLAY",
        "ASYMMETRIC",
        "SHIRT_STYLE",
    }:
        return False
    return True


def _thread_palette(finish: str, palette: dict[str, str]) -> dict[str, str]:
    if finish in {"ZARI", "ZARDOZI", "TEMPLE"}:
        primary = palette["metallic"]
        secondary = palette["cloth_secondary"]
    elif finish in {"SEQUIN", "MIRROR"}:
        primary = palette["metallic"]
        secondary = palette["thread_contrast"]
    elif finish == "PEARL_BEAD":
        primary = "pearl white"
        secondary = palette["thread_contrast"]
    elif finish in {"AARI_MAGGAM", "THREAD", "LACE_APPLIQUE"}:
        primary = palette["thread_contrast"]
        secondary = palette["cloth_accent"]
    else:
        primary = palette["cloth_accent"]
        secondary = palette["cloth_primary"]
    return {"primary": primary, "secondary": secondary}


def _candidate_score(
    lane: DesignLane,
    neckline_index: int,
    sleeve_index: int,
    back_index: int,
) -> int:
    lane_priority = {
        "CLASSIC_EVERYDAY": 20,
        "SILK_HERITAGE": 18,
        "FESTIVE_EMBROIDERED": 16,
        "WEDDING_BRIDAL": 15,
        "CONTEMPORARY_STATEMENT": 14,
    }[lane.key]
    return lane_priority * 100 - neckline_index * 3 - sleeve_index * 2 - back_index


def _select_balanced_candidates(
    candidates: list[tuple[int, str, str, str, str, str, int, int, int, int]],
    lane: DesignLane,
) -> list[tuple[int, str, str, str, str, str, int, int, int, int]]:
    grouped: dict[int, list[tuple[int, str, str, str, str, str, int, int, int, int]]] = {
        index: [] for index in range(len(lane.silhouettes))
    }
    for candidate in candidates:
        grouped[candidate[6]].append(candidate)
    for group in grouped.values():
        group.sort(key=lambda candidate: (-candidate[0], candidate[1:6]))

    selected: list[tuple[int, str, str, str, str, str, int, int, int, int]] = []
    while len(selected) < lane.count:
        added = False
        for silhouette_index in range(len(lane.silhouettes)):
            group = grouped[silhouette_index]
            if not group:
                continue
            selected.append(group.pop(0))
            added = True
            if len(selected) == lane.count:
                break
        if not added:
            raise RuntimeError(f"Lane {lane.key} ran out of balanced candidates")
    return selected


def _apply_item_identity(item: dict[str, Any], item_number: int) -> None:
    structural_key = ":".join(
        item[field] for field in ("silhouette", "neckline", "sleeve", "back")
    )
    palette_id = PALETTE_SEQUENCE[
        _stable_index(
            f"wearo-colour-assignment-v1:{structural_key}", len(PALETTE_SEQUENCE)
        )
    ]
    palette = PALETTES[palette_id]
    finish = FINISH_SEQUENCE[
        _stable_index(
            f"wearo-embroidery-assignment-v1:{structural_key}", len(FINISH_SEQUENCE)
        )
    ]
    item["embellishment"] = finish
    thread_palette = _thread_palette(item["embellishment"], palette)
    item["model_code"] = f"BL-{item_number:04d}"
    item["generation_batch"] = ((item_number - 1) // 100) + 1
    item["colourway"] = {
        "palette_id": palette_id,
        "palette_label": palette["label"],
        "cloth_primary": palette["cloth_primary"],
        "cloth_secondary": palette["cloth_secondary"],
        "cloth_accent": palette["cloth_accent"],
        "thread_primary": thread_palette["primary"],
        "thread_secondary": thread_palette["secondary"],
    }
    item["title"] = " / ".join(
        (
            SILHOUETTES[item["silhouette"]],
            NECKLINES[item["neckline"]],
            SLEEVES[item["sleeve"]],
            BACKS[item["back"]],
            FINISHES[finish],
        )
    )
    search_terms = [
        item["catalogue_group_label"],
        SILHOUETTES[item["silhouette"]],
        NECKLINES[item["neckline"]],
        SLEEVES[item["sleeve"]],
        BACKS[item["back"]],
        FINISHES[item["embellishment"]],
        palette["label"],
        *item["recommended_fabrics"],
    ]
    item["search_terms"] = sorted({_slug(term) for term in search_terms})


def build_catalogue() -> list[dict[str, Any]]:
    lane_by_silhouette: dict[str, DesignLane] = {}
    for lane in LANES:
        for silhouette in lane.silhouettes:
            lane_by_silhouette.setdefault(silhouette, lane)

    silhouette_batches: dict[str, list[dict[str, Any]]] = {
        silhouette: [] for silhouette in SILHOUETTES
    }
    palette = PALETTES[PALETTE_SEQUENCE[0]]
    for silhouette in SILHOUETTES:
        lane = lane_by_silhouette[silhouette]
        for neckline in NECKLINES:
            for sleeve in SLEEVES:
                for back in BACKS:
                    silhouette_batches[silhouette].append(
                        {
                            "model_code": "",
                            "generation_batch": 0,
                            "title": "",
                            "catalogue_group": lane.key,
                            "catalogue_group_label": lane.label,
                            "silhouette": silhouette,
                            "neckline": neckline,
                            "sleeve": sleeve,
                            "back": back,
                            "embellishment": DEFAULT_FINISH,
                            "recommended_fabrics": list(lane.fabrics),
                            "colourway": {
                                "palette_id": PALETTE_SEQUENCE[0],
                                "palette_label": palette["label"],
                                "cloth_primary": palette["cloth_primary"],
                                "cloth_secondary": palette["cloth_primary"],
                                "cloth_accent": palette["cloth_primary"],
                                "thread_primary": palette["cloth_primary"],
                                "thread_secondary": palette["cloth_primary"],
                            },
                            "search_terms": [],
                            "approval_state": "PENDING",
                            "image_state": "NOT_GENERATED",
                            "image_s3_key": None,
                        }
                    )
    interleaved: list[dict[str, Any]] = []
    for offset in range(max(len(batch) for batch in silhouette_batches.values())):
        for silhouette in SILHOUETTES:
            batch = silhouette_batches[silhouette]
            if offset < len(batch):
                interleaved.append(batch[offset])
    items = interleaved
    for item_number, item in enumerate(items, 1):
        _apply_item_identity(item, item_number)

    if len(items) != EXPECTED_CATALOGUE_SIZE:
        raise RuntimeError(
            f"Expected {EXPECTED_CATALOGUE_SIZE} designs, generated {len(items)}"
        )
    return items


def write_catalogue(output_path: Path) -> None:
    items = build_catalogue()
    payload = {
        "catalogue_version": CATALOGUE_VERSION,
        "total_models": len(items),
        "colour_rule": (
            "Each design receives one deterministic dominant cloth colour; "
            "colours are not permutations or colour combinations."
        ),
        "finish_rule": (
            "Each design receives one deterministic finish from the UI embroidery options; "
            "finishes are not permutations."
        ),
        "body_profile_fields": [],
        "items": items,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate Wearo's full structural blouse pre-catalogue."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("blouse_catalogue/generated/blouse_catalogue.json"),
    )
    args = parser.parse_args()
    write_catalogue(args.output)
    print(f"Generated {EXPECTED_CATALOGUE_SIZE:,} blouse designs at {args.output}")


if __name__ == "__main__":
    main()
