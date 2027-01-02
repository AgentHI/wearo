from blouse_catalogue.generate_catalogue import (
    CATALOGUE_VERSION,
    EXPECTED_CATALOGUE_SIZE,
    build_catalogue,
)


def test_catalogue_has_every_structural_design_combination() -> None:
    items = build_catalogue()

    assert EXPECTED_CATALOGUE_SIZE == 40320
    assert len(items) == EXPECTED_CATALOGUE_SIZE
    assert len({item["model_code"] for item in items}) == EXPECTED_CATALOGUE_SIZE
    assert len(
        {
            (
                item["silhouette"],
                item["neckline"],
                item["sleeve"],
                item["back"],
            )
            for item in items
        }
    ) == EXPECTED_CATALOGUE_SIZE


def test_colour_and_embroidery_are_varied_without_multiplying_designs() -> None:
    items = build_catalogue()

    assert len({item["colourway"]["palette_id"] for item in items}) >= 50
    assert {
        item["embellishment"] for item in items
    } == {"PLAIN", "THREAD", "ZARDOZI", "SEQUIN", "MIRROR", "PEARL_BEAD", "LACE_APPLIQUE"}
    assert all(
        item["colourway"]["cloth_primary"]
        == item["colourway"]["cloth_secondary"]
        == item["colourway"]["cloth_accent"]
        for item in items
    )
    assert all(item["colourway"]["thread_primary"] for item in items)
    assert all(item["approval_state"] == "PENDING" for item in items)
    assert all(item["image_state"] == "NOT_GENERATED" for item in items)


def test_catalogue_starts_with_distinct_main_styles_and_randomized_colours() -> None:
    items = build_catalogue()

    assert len({item["silhouette"] for item in items}) >= 10
    assert len({item["silhouette"] for item in items[:10]}) == 10
    assert len({item["colourway"]["palette_id"] for item in items[:10]}) > 1
    assert len({item["embellishment"] for item in items[:10]}) > 1


def test_catalogue_covers_all_structural_dimensions() -> None:
    items = build_catalogue()

    assert len({item["silhouette"] for item in items}) == 12
    assert len({item["neckline"] for item in items}) == 14
    assert len({item["sleeve"] for item in items}) == 15
    assert len({item["back"] for item in items}) == 16


def test_catalogue_has_current_version() -> None:
    assert CATALOGUE_VERSION == "wearo-blouse-precatalogue-v7"
