from pathlib import Path

from blouse_catalogue.generate_images import (
    ALL_VIEWS,
    build_image_prompt,
    canonical_s3_url,
    catalogue_fingerprint,
    image_object_key,
    load_model_reference,
    parse_views,
)
from blouse_catalogue.review_server import parse_search_filters, search_terms


def test_image_keys_and_urls_are_stable() -> None:
    key = image_object_key("BL-0001", "sheet")

    assert key == "private/blouse-catalogue/BL-0001/catalogue-sheet.png"
    assert (
        canonical_s3_url("wearo-private", "ap-south-1", key)
        == "https://wearo-private.s3.ap-south-1.amazonaws.com/private/blouse-catalogue/BL-0001/catalogue-sheet.png"
    )


def test_prompt_includes_exact_design_and_colour_metadata() -> None:
    item = {
        "title": "Princess-seam blouse / Round neck / Elbow sleeves / Closed back / Zari work",
        "silhouette": "PRINCESS_SEAM",
        "neckline": "ROUND",
        "sleeve": "ELBOW",
        "back": "CLOSED",
        "embellishment": "ZARI",
        "recommended_fabrics": ["raw silk"],
        "colourway": {
            "cloth_primary": "ruby red",
            "cloth_secondary": "deep maroon",
            "cloth_accent": "antique gold",
            "thread_primary": "antique gold",
            "thread_secondary": "deep maroon",
        },
    }

    prompt = build_image_prompt(item, "SHEET")

    assert "ruby red" in prompt
    assert "antique gold" in prompt
    assert "raw silk" in prompt
    assert "Wearo adult model reference" in prompt
    assert "visibly wearing the blouse" in prompt
    assert "never crop the head" in prompt
    assert "full front view" in prompt
    assert "exactly four clean portrait panels" in prompt


def test_model_reference_loader_returns_openai_compatible_reference(tmp_path) -> None:
    image_path = tmp_path / "model.png"
    image_path.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0dIDAT\x08\xd7c\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB\x60\x82"
    )

    label, content, mime_type, checksum = load_model_reference(image_path)

    assert label == "wearo-model"
    assert content == image_path.read_bytes()
    assert mime_type == "image/png"
    assert len(checksum) == 64


def test_catalogue_fingerprint_changes_when_main_design_changes() -> None:
    item = {
        "catalogue_group": "CLASSIC_EVERYDAY",
        "silhouette": "CLASSIC_FITTED",
        "neckline": "ROUND",
        "sleeve": "SHORT",
        "back": "CLOSED",
        "embellishment": "PLAIN",
        "recommended_fabrics": ["cotton"],
        "colourway": {"palette_id": "RUBY_ANTIQUE_GOLD", "cloth_primary": "ruby red"},
    }

    original = catalogue_fingerprint(item)
    item["silhouette"] = "PEPLUM"

    assert catalogue_fingerprint(item) != original


def test_parse_views_accepts_only_one_composite_sheet() -> None:
    assert parse_views("sheet") == ("SHEET",)
    assert set(parse_views("SHEET")) <= set(ALL_VIEWS)

    try:
        parse_views("front,back")
    except ValueError as error:
        assert "comma-separated subset" in str(error)
    else:
        raise AssertionError("duplicate views should be rejected")


def test_ready_catalogue_images_are_automatically_approved() -> None:
    source = Path("blouse_catalogue/generate_images.py").read_text()
    migration = Path(
        "apps/api/migrations/versions/20270102_0121_accept_generated_blouse_catalogue.py"
    ).read_text()

    assert "WHEN :state = 'READY' THEN 'APPROVED'" in source
    assert "WHERE image_state='READY' AND approval_state <> 'APPROVED'" in migration


def test_natural_language_search_maps_to_predefined_filters() -> None:
    assert parse_search_filters("festive round neck with short sleeves and zari") == {
        "catalogue_group": "FESTIVE_EMBROIDERED",
        "neckline": "ROUND",
        "sleeve": "SHORT",
        "embellishment": "ZARI",
    }


def test_natural_language_search_supports_aliases_and_all_filter_groups() -> None:
    assert parse_search_filters(
        "modern blouse with a sweetheart neckline, three-quarter sleeves, and mirror work"
    ) == {
        "catalogue_group": "CONTEMPORARY_STATEMENT",
        "neckline": "SWEETHEART",
        "sleeve": "THREE_QUARTER",
        "embellishment": "MIRROR",
    }


def test_natural_language_search_removes_filter_words_before_text_matching() -> None:
    assert search_terms("festive blouse for a ruby saree with boat neck and zardozi") == [
        "ruby"
    ]
