from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

from PIL import Image, UnidentifiedImageError
from sqlalchemy import Engine, text

from apps.api.wearo_api.database import create_database_engine
from apps.api.wearo_api.environment import load_wearo_environment
from apps.api.wearo_api.external_runtime import RequestsJsonTransport, RequestsMultipartTransport
from apps.api.wearo_api.media_runtime import S3PrivateBlobStore, private_blob_store_from_env
from apps.api.wearo_api.render_provider import OpenAIImageDesignAdapter, ProviderError

from .generate_catalogue import CATALOGUE_VERSION, EXPECTED_CATALOGUE_SIZE, build_catalogue

DEFAULT_MODEL = "gpt-image-2.6-sunburst"
DEFAULT_VIEWS = ("SHEET",)
ALL_VIEWS = ("SHEET",)
IMAGE_SIZE = "1024x1536"
SAFETY_IDENTIFIER = "wearo-blouse-catalogue-v1"
MODEL_REFERENCE_LABEL = "wearo-model"
DEFAULT_MODEL_REFERENCE = (
    Path(__file__).resolve().parents[1]
    / "apps/web/public/tryon-assets/blouse/lotus-muse.webp"
)


def image_object_key(model_code: str, view_type: str) -> str:
    normalized_view = view_type.strip().lower()
    if normalized_view not in {view.lower() for view in ALL_VIEWS}:
        raise ValueError(f"Unsupported blouse image view: {view_type}")
    return f"private/blouse-catalogue/{model_code}/catalogue-sheet.png"


def canonical_s3_url(bucket: str, region: str, object_key: str) -> str:
    if not bucket.strip() or not region.strip():
        raise ValueError("S3 bucket and region are required")
    host = (
        f"{bucket}.s3.amazonaws.com"
        if region == "us-east-1"
        else f"{bucket}.s3.{region}.amazonaws.com"
    )
    return f"https://{host}/{quote(object_key, safe='/')}"


def build_image_prompt(item: dict[str, Any], view_type: str) -> str:
    colourway = item["colourway"]
    if view_type != "SHEET":
        raise ValueError("Blouse catalogue generation uses one SHEET image per design")
    finish = item["embellishment"]
    return (
        "Create one premium Indian blouse try-on catalogue contact sheet using the provided "
        "Wearo adult model reference. Use the reference as the identity and styling anchor, "
        "and keep the exact same adult woman in every panel: face, hair, skin tone, apparent "
        "age, body proportions, pose quality, and camera style must remain consistent. Replace "
        "only the blouse from the reference with the specified generated blouse design. "
        "Arrange exactly four clean portrait panels in a 2x2 layout: a full front view, a full "
        "back view, a full three-quarter side view, and a close-up detail view focused on the "
        "neckline, sleeve construction, fabric texture, and embroidery. In the front, back, and "
        "side panels, center the model inside generous safe margins and show her completely from "
        "the top of her head through her waist or hips; never crop the head, face, shoulders, "
        "arms, blouse, or panel edges. The front model faces the camera, the back model faces "
        "away from the camera, and the side model is a clear profile. The model must be visibly "
        "wearing the blouse in every panel, with a simple neutral ivory saree context kept "
        "consistent so the blouse remains clear and the pallu does not cover the blouse. Keep "
        "the existing model styling and jewellery consistent; do not introduce new people, "
        "faces, hands, accessories, text, logo, watermark, or extra garments. "
        f"The blouse silhouette is {item['silhouette']}, neckline is {item['neckline']}, "
        f"sleeve design is {item['sleeve']}, back design is {item['back']}, "
        f"and finish is {finish}. "
        f"Use one exact dominant cloth colour: {colourway['cloth_primary']}. "
        "Do not introduce colour blocking, a second cloth colour, contrast panels, "
        "or a multicolour blouse. "
        f"Use {colourway['thread_primary']} as the main embroidery thread and "
        f"{colourway['thread_secondary']} as the secondary thread. "
        f"The recommended fabric family is {', '.join(item['recommended_fabrics'])}. "
        "Keep the colours, thread placement, and construction faithful to the specification, "
        "with refined studio lighting, "
        "a warm ivory background, realistic textile texture, and an elegant luxury Indian fashion "
        "catalogue style. Keep the same model and the same blouse design consistent across all "
        "four panels. This is a portrait contact sheet, not a cropped landscape collage. "
        "Do not add panel labels, typography, logos, or watermarks; the application will "
        "label the panels."
    )


def load_model_reference(path: Path) -> tuple[str, bytes, str, str]:
    if not path.is_file():
        raise ValueError(f"Wearo model reference was not found: {path}")
    content = path.read_bytes()
    try:
        with Image.open(io.BytesIO(content)) as image:
            image.load()
            mime_type = Image.MIME.get(image.format or "")
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValueError(f"Wearo model reference is not a valid image: {path}") from None
    if mime_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise ValueError(f"Wearo model reference must be JPEG, PNG, or WebP: {path}")
    return (
        MODEL_REFERENCE_LABEL,
        content,
        mime_type,
        hashlib.sha256(content).hexdigest(),
    )


def inspect_generated_image(content: bytes) -> tuple[str, int, int]:
    try:
        with Image.open(io.BytesIO(content)) as image:
            image.load()
            if image.format != "PNG":
                raise UnidentifiedImageError
            width, height = image.size
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValueError("OpenAI returned an invalid PNG image") from None
    if width < 64 or height < 64:
        raise ValueError("OpenAI returned an image below the minimum dimensions")
    return "image/png", width, height


def load_catalogue(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return build_catalogue()
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.get("items")
    if payload.get("catalogue_version") != CATALOGUE_VERSION:
        return build_catalogue()
    if not isinstance(items, list) or len(items) != EXPECTED_CATALOGUE_SIZE:
        raise ValueError(
            f"Catalogue JSON must contain exactly {EXPECTED_CATALOGUE_SIZE:,} items"
        )
    return items


def catalogue_fingerprint(item: dict[str, Any]) -> str:
    design = {
        "catalogue_version": CATALOGUE_VERSION,
        "catalogue_group": item["catalogue_group"],
        "silhouette": item["silhouette"],
        "neckline": item["neckline"],
        "sleeve": item["sleeve"],
        "back": item["back"],
        "embellishment": item["embellishment"],
        "recommended_fabrics": item["recommended_fabrics"],
        "colourway": item["colourway"],
    }
    return hashlib.sha256(
        json.dumps(design, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def clear_catalogue(engine: Engine, blobs: S3PrivateBlobStore) -> dict[str, int]:
    with engine.begin() as connection:
        object_keys = connection.execute(
            text("SELECT object_key FROM blouse_catalogue_images")
        ).scalars().all()
        for object_key in object_keys:
            blobs.delete(object_key)
        image_count = connection.execute(
            text("DELETE FROM blouse_catalogue_images")
        ).rowcount or 0
        item_count = connection.execute(
            text("DELETE FROM blouse_catalogue_items")
        ).rowcount or 0
    return {"items": int(item_count), "images": int(image_count)}


class BlouseImagePipeline:
    def __init__(
        self,
        engine: Engine,
        blobs: S3PrivateBlobStore,
        adapter: OpenAIImageDesignAdapter,
        *,
        region: str,
        model_reference: tuple[str, bytes, str],
        model_reference_sha256: str,
        model_reference_source: str,
        views: tuple[str, ...] = DEFAULT_VIEWS,
        force: bool = False,
    ) -> None:
        self.engine = engine
        self.blobs = blobs
        self.adapter = adapter
        self.region = region
        self.model_reference = model_reference
        self.model_reference_sha256 = model_reference_sha256
        self.model_reference_source = model_reference_source
        self.views = views
        self.force = force

    def seed_catalogue(self, items: list[dict[str, Any]]) -> None:
        with self.engine.connect() as connection:
            current_count = connection.execute(
                text(
                    "SELECT count(*) FROM blouse_catalogue_items "
                    "WHERE attributes->>'catalogue_version' = :catalogue_version"
                ),
                {"catalogue_version": CATALOGUE_VERSION},
            ).scalar_one()
        if int(current_count) == len(items):
            return
        with self.engine.begin() as connection:
            for item in items:
                self._upsert_item(item, connection)

    def next_batch_items(
        self, items_by_code: dict[str, dict[str, Any]], batch_size: int, limit: int | None
    ) -> tuple[int | None, list[dict[str, Any]]]:
        requested_limit = limit if limit is not None else batch_size
        if requested_limit < 1:
            raise ValueError("limit must be positive")
        query_parameters = {"force_mode": self.force}
        with self.engine.begin() as connection:
            batch_number = connection.execute(
                text(
                    "SELECT min(generation_batch) FROM blouse_catalogue_items "
                    "WHERE approval_state <> 'REJECTED' AND ("
                    "(:force_mode = true AND image_state <> 'GENERATING') "
                    "OR (:force_mode = false AND ("
                    "image_state IN ('NOT_GENERATED', 'FAILED') "
                    "OR (image_state = 'GENERATING' "
                    "AND updated_at < now() - interval '30 minutes')))"
                    ")"
                ),
                query_parameters,
            ).scalar_one()
            if batch_number is None:
                return None, []
            batch_rows = connection.execute(
                text(
                    "SELECT item_id, model_code, generation_batch "
                    "FROM blouse_catalogue_items "
                    "WHERE approval_state <> 'REJECTED' AND ("
                    "(:force_mode = true AND image_state <> 'GENERATING') "
                    "OR (:force_mode = false AND ("
                    "image_state IN ('NOT_GENERATED', 'FAILED') "
                    "OR (image_state = 'GENERATING' "
                    "AND updated_at < now() - interval '30 minutes')))"
                    ") "
                    "ORDER BY model_code LIMIT :requested_limit FOR UPDATE SKIP LOCKED"
                ),
                {
                    "requested_limit": requested_limit,
                    **query_parameters,
                },
            ).mappings().all()
            for row in batch_rows:
                connection.execute(
                    text(
                        "UPDATE blouse_catalogue_items SET image_state = 'GENERATING', "
                        "updated_at = now() WHERE item_id = :item_id"
                    ),
                    {"item_id": row["item_id"]},
                )
        candidates = [items_by_code[row["model_code"]] for row in batch_rows]
        return int(batch_number), candidates

    def import_item(self, item: dict[str, Any]) -> dict[str, int]:
        item_id = self._upsert_item(item)
        fingerprint = catalogue_fingerprint(item)
        generated = 0
        skipped = 0
        failed = 0
        self._set_image_state(item_id, "GENERATING", self.adapter.model, None, {})
        for view_type in self.views:
            if not self.force and self._image_exists(item_id, view_type, fingerprint):
                skipped += 1
                continue
            prompt = build_image_prompt(item, view_type)
            object_key = image_object_key(item["model_code"], view_type)
            try:
                response = self.adapter.generate(
                    prompt=prompt,
                    references=[self.model_reference],
                    safety_identifier=SAFETY_IDENTIFIER,
                    size=IMAGE_SIZE,
                )
                mime_type, width, height = inspect_generated_image(response.image)
                self.blobs.put(object_key, response.image, mime_type)
                self._upsert_image(
                    item_id=item_id,
                    view_type=view_type,
                    object_key=object_key,
                    image_url=canonical_s3_url(self.blobs.bucket, self.region, object_key),
                    mime_type=mime_type,
                    content_sha256=hashlib.sha256(response.image).hexdigest(),
                    width=width,
                    height=height,
                    prompt=prompt,
                    response=response,
                    catalogue_fingerprint=fingerprint,
                )
                generated += 1
            except (ProviderError, ValueError, OSError) as error:
                failed += 1
                self._set_image_state(
                    item_id,
                    "FAILED",
                    self.adapter.model,
                    prompt,
                    {
                        "error": str(error),
                        "view_type": view_type,
                        "model_reference_source": self.model_reference_source,
                        "model_reference_sha256": self.model_reference_sha256,
                        "catalogue_fingerprint": fingerprint,
                    },
                )
                continue
        if failed:
            state = "FAILED"
        elif self._has_all_views(item_id, fingerprint):
            state = "READY"
        else:
            state = "NOT_GENERATED"
        self._set_image_state(item_id, state, self.adapter.model, None, {})
        return {"generated": generated, "skipped": skipped, "failed": failed}

    def _upsert_item(self, item: dict[str, Any], connection: Any | None = None) -> str:
        statement = text(
            """
            INSERT INTO blouse_catalogue_items (
                model_code, title, catalogue_group, silhouette, neckline, sleeve, back_style,
                embellishment, generation_batch, recommended_fabrics, colourway,
                search_terms, attributes
            ) VALUES (
                :model_code, :title, :catalogue_group, :silhouette, :neckline, :sleeve, :back_style,
                :embellishment, :generation_batch, CAST(:recommended_fabrics AS jsonb),
                CAST(:colourway AS jsonb),
                CAST(:search_terms AS jsonb), CAST(:attributes AS jsonb)
            )
            ON CONFLICT (model_code) DO UPDATE SET
                title = EXCLUDED.title,
                catalogue_group = EXCLUDED.catalogue_group,
                silhouette = EXCLUDED.silhouette,
                neckline = EXCLUDED.neckline,
                sleeve = EXCLUDED.sleeve,
                back_style = EXCLUDED.back_style,
                embellishment = EXCLUDED.embellishment,
                generation_batch = EXCLUDED.generation_batch,
                recommended_fabrics = EXCLUDED.recommended_fabrics,
                colourway = EXCLUDED.colourway,
                search_terms = EXCLUDED.search_terms,
                attributes = EXCLUDED.attributes,
                approval_state = CASE
                    WHEN blouse_catalogue_items.attributes->>'catalogue_fingerprint'
                         IS DISTINCT FROM EXCLUDED.attributes->>'catalogue_fingerprint'
                    THEN 'PENDING'
                    ELSE blouse_catalogue_items.approval_state
                END,
                image_state = CASE
                    WHEN blouse_catalogue_items.attributes->>'catalogue_fingerprint'
                         IS DISTINCT FROM EXCLUDED.attributes->>'catalogue_fingerprint'
                    THEN 'NOT_GENERATED'
                    ELSE blouse_catalogue_items.image_state
                END,
                generation_prompt = CASE
                    WHEN blouse_catalogue_items.attributes->>'catalogue_fingerprint'
                         IS DISTINCT FROM EXCLUDED.attributes->>'catalogue_fingerprint'
                    THEN NULL
                    ELSE blouse_catalogue_items.generation_prompt
                END,
                generation_metadata = CASE
                    WHEN blouse_catalogue_items.attributes->>'catalogue_fingerprint'
                         IS DISTINCT FROM EXCLUDED.attributes->>'catalogue_fingerprint'
                    THEN '{}'::jsonb
                    ELSE blouse_catalogue_items.generation_metadata
                END,
                updated_at = now()
            RETURNING item_id
            """
        )
        parameters = {
            "model_code": item["model_code"],
            "title": item["title"],
            "catalogue_group": item["catalogue_group"],
            "silhouette": item["silhouette"],
            "neckline": item["neckline"],
            "sleeve": item["sleeve"],
            "back_style": item["back"],
            "embellishment": item["embellishment"],
            "generation_batch": item["generation_batch"],
            "recommended_fabrics": json.dumps(item["recommended_fabrics"]),
            "colourway": json.dumps(item["colourway"]),
            "search_terms": json.dumps(item["search_terms"]),
            "attributes": json.dumps(
                {
                    "catalogue_group_label": item["catalogue_group_label"],
                    "source": "wearo-blouse-precatalogue",
                    "catalogue_version": CATALOGUE_VERSION,
                    "catalogue_fingerprint": catalogue_fingerprint(item),
                }
            ),
        }
        if connection is None:
            with self.engine.begin() as owned_connection:
                item_id = owned_connection.execute(statement, parameters).scalar_one()
        else:
            item_id = connection.execute(statement, parameters).scalar_one()
        return str(item_id)

    def _image_exists(self, item_id: str, view_type: str, fingerprint: str) -> bool:
        with self.engine.connect() as connection:
            return bool(
                connection.execute(
                    text(
                        "SELECT 1 FROM blouse_catalogue_images "
                        "WHERE item_id = :item_id AND view_type = :view_type "
                        "AND generation_metadata->>'catalogue_fingerprint' = :fingerprint"
                    ),
                    {"item_id": item_id, "view_type": view_type, "fingerprint": fingerprint},
                ).first()
            )

    def _upsert_image(
        self,
        *,
        item_id: str,
        view_type: str,
        object_key: str,
        image_url: str,
        mime_type: str,
        content_sha256: str,
        width: int,
        height: int,
        prompt: str,
        response: Any,
        catalogue_fingerprint: str,
    ) -> None:
        generation_metadata = {
            "provider": response.provider,
            "region": response.region,
            "request_id": response.request_id,
            "attempts": response.attempts,
            "usage": response.usage,
            "view_type": "SHEET",
            "view_layout": ["FRONT", "BACK", "SIDE", "DETAIL"],
            "image_size": IMAGE_SIZE,
            "model_reference_source": self.model_reference_source,
            "model_reference_sha256": self.model_reference_sha256,
            "catalogue_fingerprint": catalogue_fingerprint,
        }
        statement = text(
            """
            INSERT INTO blouse_catalogue_images (
                item_id, view_type, object_key, image_url, mime_type, content_sha256,
                width, height, generation_model, generation_prompt, generation_metadata
            ) VALUES (
                :item_id, :view_type, :object_key, :image_url, :mime_type, :content_sha256,
                :width, :height, :generation_model, :generation_prompt,
                CAST(:generation_metadata AS jsonb)
            )
            ON CONFLICT (item_id, view_type) DO UPDATE SET
                object_key = EXCLUDED.object_key,
                image_url = EXCLUDED.image_url,
                mime_type = EXCLUDED.mime_type,
                content_sha256 = EXCLUDED.content_sha256,
                width = EXCLUDED.width,
                height = EXCLUDED.height,
                generation_model = EXCLUDED.generation_model,
                generation_prompt = EXCLUDED.generation_prompt,
                generation_metadata = EXCLUDED.generation_metadata,
                updated_at = now()
            """
        )
        with self.engine.begin() as connection:
            connection.execute(
                statement,
                {
                    "item_id": item_id,
                    "view_type": view_type,
                    "object_key": object_key,
                    "image_url": image_url,
                    "mime_type": mime_type,
                    "content_sha256": content_sha256,
                    "width": width,
                    "height": height,
                    "generation_model": response.model,
                    "generation_prompt": prompt,
                    "generation_metadata": json.dumps(generation_metadata),
                },
            )

    def _has_all_views(self, item_id: str, fingerprint: str) -> bool:
        with self.engine.connect() as connection:
            count = connection.execute(
                text(
                    "SELECT count(*) FROM blouse_catalogue_images "
                    "WHERE item_id = :item_id AND view_type = ANY(:views)"
                    " AND generation_metadata->>'catalogue_fingerprint' = :fingerprint"
                ),
                {"item_id": item_id, "views": list(self.views), "fingerprint": fingerprint},
            ).scalar_one()
        return int(count) == len(self.views)

    def _set_image_state(
        self,
        item_id: str,
        state: str,
        model: str,
        prompt: str | None,
        metadata: dict[str, Any],
    ) -> None:
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE blouse_catalogue_items
                    SET image_state = :state,
                        approval_state = CASE
                            WHEN :state = 'READY' THEN 'APPROVED'
                            ELSE approval_state
                        END,
                        generation_model = :model,
                        generation_prompt = COALESCE(:prompt, generation_prompt),
                        generation_metadata = CASE
                            WHEN CAST(:metadata AS jsonb) = '{}'::jsonb THEN generation_metadata
                            ELSE CAST(:metadata AS jsonb)
                        END,
                        updated_at = now()
                    WHERE item_id = :item_id
                    """
                ),
                {
                    "item_id": item_id,
                    "state": state,
                    "model": model,
                    "prompt": prompt,
                    "metadata": json.dumps(metadata),
                },
            )


def parse_views(value: str) -> tuple[str, ...]:
    views = tuple(part.strip().upper() for part in value.split(",") if part.strip())
    if not views or any(view not in ALL_VIEWS for view in views) or len(set(views)) != len(views):
        raise ValueError(f"Views must be a comma-separated subset of: {', '.join(ALL_VIEWS)}")
    return views


def main() -> None:
    load_wearo_environment()
    parser = argparse.ArgumentParser(
        description="Generate blouse catalogue views with GPT Image and upload them to private S3."
    )
    parser.add_argument(
        "--catalogue",
        type=Path,
        default=Path("blouse_catalogue/generated/blouse_catalogue.json"),
    )
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--views", default=','.join(DEFAULT_VIEWS))
    parser.add_argument(
        "--model", default=os.environ.get("WEARO_BLOUSE_IMAGE_MODEL", DEFAULT_MODEL)
    )
    parser.add_argument(
        "--model-image",
        type=Path,
        default=Path(os.environ.get("WEARO_BLOUSE_MODEL_IMAGE", DEFAULT_MODEL_REFERENCE)),
        help="Wearo adult model reference image; defaults to the shared blouse model asset",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Regenerate the current earliest pending batch and replace its images in place",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Delete all blouse catalogue rows and their referenced private S3 objects, then exit",
    )
    args = parser.parse_args()
    if args.batch_size < 1 or (args.limit is not None and args.limit < 1):
        raise SystemExit("--batch-size and --limit must be positive")
    try:
        views = parse_views(args.views)
    except ValueError as error:
        raise SystemExit(str(error)) from error

    database_url = os.environ.get("WEARO_DATABASE_URL", "")
    if not database_url:
        raise SystemExit("WEARO_DATABASE_URL is required")
    blobs = private_blob_store_from_env()
    if not isinstance(blobs, S3PrivateBlobStore):
        raise SystemExit(
            "Set WEARO_PRIVATE_STORAGE_BACKEND=S3 for blouse catalogue image generation"
        )
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    engine = create_database_engine(
        database_url,
        application_name="wearo-blouse-image-pipeline",
        pool_size=1,
        pool_timeout_seconds=30,
    )
    if args.clear:
        result = clear_catalogue(engine, blobs)
        if args.catalogue.exists():
            args.catalogue.unlink()
        print(
            "Cleared blouse catalogue: "
            f"{result['items']} items, {result['images']} images, and the generated catalogue file"
        )
        return
    openai_api_key = os.environ.get("WEARO_OPENAI_API_KEY", "")
    if not openai_api_key:
        raise SystemExit("WEARO_OPENAI_API_KEY is required")
    try:
        model_label, model_bytes, model_mime, model_sha256 = load_model_reference(
            args.model_image
        )
    except ValueError as error:
        raise SystemExit(str(error)) from error
    adapter = OpenAIImageDesignAdapter(
        RequestsMultipartTransport(),
        api_key=openai_api_key,
        generation_transport=RequestsJsonTransport(transport_error_code="OPENAI_TRANSPORT_ERROR"),
        model=args.model,
    )
    items = load_catalogue(args.catalogue)
    items_by_code = {item["model_code"]: item for item in items}
    pipeline = BlouseImagePipeline(
        engine,
        blobs,
        adapter,
        region=region,
        model_reference=(model_label, model_bytes, model_mime),
        model_reference_sha256=model_sha256,
        model_reference_source=str(args.model_image),
        views=views,
        force=args.force,
    )
    pipeline.seed_catalogue(items)
    try:
        batch_number, selected_items = pipeline.next_batch_items(
            items_by_code, args.batch_size, args.limit
        )
    except (RuntimeError, ValueError) as error:
        raise SystemExit(str(error)) from error
    if batch_number is None:
        print("All catalogue images are generated or currently in progress.")
        return
    print(f"Generating batch {batch_number}: {len(selected_items)} designs")
    totals = {"generated": 0, "skipped": 0, "failed": 0}
    for item in selected_items:
        result = pipeline.import_item(item)
        for key, value in result.items():
            totals[key] += value
        print(f"{item['model_code']}: {result}")
    print(f"Completed batch {batch_number}: {totals}")


if __name__ == "__main__":
    main()
