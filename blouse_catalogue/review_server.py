from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel
from sqlalchemy import Engine, text

from apps.api.wearo_api.database import create_database_engine
from apps.api.wearo_api.environment import load_wearo_environment
from apps.api.wearo_api.media_runtime import PrivateBlobStore, private_blob_store_from_env

UI_PATH = Path(__file__).with_name("review_ui.html")
VIEW_TYPES = ("SHEET",)
OPTION_QUERIES = {
    "catalogue_group": "SELECT DISTINCT catalogue_group FROM blouse_catalogue_items "
    "WHERE catalogue_group IS NOT NULL ORDER BY catalogue_group",
    "neckline": "SELECT DISTINCT neckline FROM blouse_catalogue_items "
    "WHERE neckline IS NOT NULL ORDER BY neckline",
    "sleeve": "SELECT DISTINCT sleeve FROM blouse_catalogue_items "
    "WHERE sleeve IS NOT NULL ORDER BY sleeve",
    "embellishment": "SELECT DISTINCT embellishment FROM blouse_catalogue_items "
    "WHERE embellishment IS NOT NULL ORDER BY embellishment",
}


class ApprovalRequest(BaseModel):
    approval_state: Literal["APPROVED", "REJECTED"]


def parse_search_filters(query: str) -> dict[str, str]:
    normalized = " ".join(query.casefold().split())
    mappings = {
        "round neck": ("neckline", "ROUND"),
        "u neck": ("neckline", "U"),
        "v neck": ("neckline", "V"),
        "square neck": ("neckline", "SQUARE"),
        "boat neck": ("neckline", "BOAT"),
        "short sleeve": ("sleeve", "SHORT"),
        "short sleeves": ("sleeve", "SHORT"),
        "elbow sleeve": ("sleeve", "ELBOW"),
        "elbow sleeves": ("sleeve", "ELBOW"),
        "full sleeve": ("sleeve", "FULL"),
        "full sleeves": ("sleeve", "FULL"),
        "thread embroidery": ("embellishment", "THREAD"),
        "zari": ("embellishment", "ZARI"),
        "zardozi": ("embellishment", "ZARDOZI"),
        "mirror work": ("embellishment", "MIRROR"),
        "wedding": ("catalogue_group", "WEDDING_BRIDAL"),
        "bridal": ("catalogue_group", "WEDDING_BRIDAL"),
        "festive": ("catalogue_group", "FESTIVE_EMBROIDERED"),
        "everyday": ("catalogue_group", "CLASSIC_EVERYDAY"),
        "heritage": ("catalogue_group", "SILK_HERITAGE"),
        "contemporary": ("catalogue_group", "CONTEMPORARY_STATEMENT"),
    }
    filters: dict[str, str] = {}
    for phrase, (field, value) in mappings.items():
        if phrase in normalized:
            filters[field] = value
    return filters


def _item_payload(row: Any) -> dict[str, Any]:
    item = dict(row)
    for key in ("colourway", "recommended_fabrics", "search_terms", "attributes"):
        if key in item and item[key] is None:
            item[key] = {} if key in {"colourway", "attributes"} else []
    return item


class CatalogueReviewService:
    def __init__(self, engine: Engine, blobs: PrivateBlobStore) -> None:
        self.engine = engine
        self.blobs = blobs

    def summary(self) -> dict[str, Any]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT approval_state, image_state, count(*) AS count "
                    "FROM blouse_catalogue_items GROUP BY approval_state, image_state"
                )
            ).mappings().all()
        return {
            "total": sum(int(row["count"]) for row in rows),
            "states": [dict(row) for row in rows],
        }

    def options(self) -> dict[str, list[str]]:
        values: dict[str, list[str]] = {}
        with self.engine.connect() as connection:
            for field, statement in OPTION_QUERIES.items():
                rows = connection.execute(text(statement)).scalars().all()
                values[field] = [str(value) for value in rows]
        return values

    def list_items(
        self,
        *,
        query: str,
        catalogue_group: str,
        neckline: str,
        sleeve: str,
        embellishment: str,
        approval_state: str,
        image_state: str,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        interpreted = parse_search_filters(query)
        filters = {
            "catalogue_group": catalogue_group or interpreted.get("catalogue_group", ""),
            "neckline": neckline or interpreted.get("neckline", ""),
            "sleeve": sleeve or interpreted.get("sleeve", ""),
            "embellishment": embellishment or interpreted.get("embellishment", ""),
        }
        parameters = {
            "query": query,
            "pattern": f"%{query}%",
            **filters,
            "approval_state": approval_state,
            "image_state": image_state,
            "limit": min(limit, 100),
            "offset": max(offset, 0),
        }
        statement = text(
            """
            SELECT item_id, model_code, generation_batch, title, catalogue_group, silhouette,
                neckline, sleeve, back_style, embellishment, recommended_fabrics, colourway,
                search_terms, attributes, approval_state, image_state, generation_model,
                generation_metadata
            FROM blouse_catalogue_items
            WHERE (:query = '' OR model_code ILIKE :pattern OR title ILIKE :pattern
                OR colourway::text ILIKE :pattern OR search_terms::text ILIKE :pattern)
                AND (:catalogue_group = '' OR catalogue_group = :catalogue_group)
                AND (:neckline = '' OR neckline = :neckline)
                AND (:sleeve = '' OR sleeve = :sleeve)
                AND (:embellishment = '' OR embellishment = :embellishment)
                AND (:approval_state = '' OR approval_state = :approval_state)
                AND (:image_state = '' OR image_state = :image_state)
            ORDER BY model_code LIMIT :limit OFFSET :offset
            """
        )
        count_statement = text(
            """
            SELECT count(*)
            FROM blouse_catalogue_items
            WHERE (:query = '' OR model_code ILIKE :pattern OR title ILIKE :pattern
                OR colourway::text ILIKE :pattern OR search_terms::text ILIKE :pattern)
                AND (:catalogue_group = '' OR catalogue_group = :catalogue_group)
                AND (:neckline = '' OR neckline = :neckline)
                AND (:sleeve = '' OR sleeve = :sleeve)
                AND (:embellishment = '' OR embellishment = :embellishment)
                AND (:approval_state = '' OR approval_state = :approval_state)
                AND (:image_state = '' OR image_state = :image_state)
            """
        )
        with self.engine.connect() as connection:
            items = connection.execute(statement, parameters).mappings().all()
            count = connection.execute(count_statement, parameters).scalar_one()
        return {
            "items": [_item_payload(item) for item in items],
            "total": int(count),
            "interpreted_filters": filters,
        }

    def image(self, model_code: str, view_type: str) -> tuple[bytes, str]:
        normalized_view = view_type.upper()
        if normalized_view not in VIEW_TYPES:
            raise HTTPException(status_code=404, detail="Unknown image view")
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT object_key, mime_type FROM blouse_catalogue_images i "
                    "JOIN blouse_catalogue_items c ON c.item_id = i.item_id "
                    "WHERE c.model_code = :model_code AND i.view_type = :view_type"
                ),
                {"model_code": model_code, "view_type": normalized_view},
            ).mappings().first()
        if row is None:
            raise HTTPException(status_code=404, detail="Image not found")
        content = self.blobs.get(row["object_key"])
        if content is None:
            raise HTTPException(status_code=404, detail="Stored image not found")
        return content, row["mime_type"]

    def set_approval(self, model_code: str, approval_state: str) -> dict[str, Any]:
        with self.engine.begin() as connection:
            row = connection.execute(
                text(
                    "SELECT image_state FROM blouse_catalogue_items "
                    "WHERE model_code = :model_code FOR UPDATE"
                ),
                {"model_code": model_code},
            ).first()
            if row is None:
                raise HTTPException(status_code=404, detail="Catalogue item not found")
            if approval_state == "APPROVED" and row["image_state"] != "READY":
                raise HTTPException(
                    status_code=409,
                    detail="Only catalogue items with all generated views can be approved",
                )
            connection.execute(
                text(
                    "UPDATE blouse_catalogue_items SET approval_state = :approval_state, "
                    "updated_at = now() WHERE model_code = :model_code"
                ),
                {"model_code": model_code, "approval_state": approval_state},
            )
        return {"model_code": model_code, "approval_state": approval_state}

    def reset_item(self, model_code: str) -> dict[str, str]:
        with self.engine.begin() as connection:
            rows = connection.execute(
                text(
                    "SELECT i.object_key FROM blouse_catalogue_images i "
                    "JOIN blouse_catalogue_items c ON c.item_id = i.item_id "
                    "WHERE c.model_code = :model_code"
                ),
                {"model_code": model_code},
            ).scalars().all()
            if not rows:
                exists = connection.execute(
                    text("SELECT 1 FROM blouse_catalogue_items WHERE model_code = :model_code"),
                    {"model_code": model_code},
                ).first()
                if exists is None:
                    raise HTTPException(status_code=404, detail="Catalogue item not found")
            for object_key in rows:
                self.blobs.delete(object_key)
            connection.execute(
                text(
                    "DELETE FROM blouse_catalogue_images WHERE item_id = "
                    "(SELECT item_id FROM blouse_catalogue_items WHERE model_code = :model_code)"
                ),
                {"model_code": model_code},
            )
            connection.execute(
                text(
                    "UPDATE blouse_catalogue_items SET approval_state = 'PENDING', "
                    "image_state = 'NOT_GENERATED', generation_metadata = '{}'::jsonb, "
                    "updated_at = now() WHERE model_code = :model_code"
                ),
                {"model_code": model_code},
            )
        return {"model_code": model_code, "status": "RESET"}

    def delete_item(self, model_code: str) -> dict[str, str]:
        with self.engine.begin() as connection:
            rows = connection.execute(
                text(
                    "SELECT i.object_key FROM blouse_catalogue_images i "
                    "JOIN blouse_catalogue_items c ON c.item_id = i.item_id "
                    "WHERE c.model_code = :model_code"
                ),
                {"model_code": model_code},
            ).scalars().all()
            exists = connection.execute(
                text("SELECT 1 FROM blouse_catalogue_items WHERE model_code = :model_code"),
                {"model_code": model_code},
            ).first()
            if exists is None:
                raise HTTPException(status_code=404, detail="Catalogue item not found")
            for object_key in rows:
                self.blobs.delete(object_key)
            connection.execute(
                text("DELETE FROM blouse_catalogue_items WHERE model_code = :model_code"),
                {"model_code": model_code},
            )
        return {"model_code": model_code, "status": "DELETED"}

    def clear_catalogue(self) -> dict[str, int]:
        with self.engine.begin() as connection:
            object_keys = connection.execute(
                text("SELECT object_key FROM blouse_catalogue_images")
            ).scalars().all()
            for object_key in object_keys:
                self.blobs.delete(object_key)
            image_count = connection.execute(
                text("DELETE FROM blouse_catalogue_images")
            ).rowcount or 0
            item_count = connection.execute(
                text("DELETE FROM blouse_catalogue_items")
            ).rowcount or 0
        return {"items": int(item_count), "images": int(image_count)}


def create_app(engine: Engine, blobs: PrivateBlobStore, *, read_only: bool = False) -> FastAPI:
    service = CatalogueReviewService(engine, blobs)
    app = FastAPI(title="Wearo temporary blouse catalogue review")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        html = UI_PATH.read_text(encoding="utf-8")
        mode = "true" if read_only else "false"
        return html.replace(
            "window.WEARO_CATALOGUE_READ_ONLY = false;",
            f"window.WEARO_CATALOGUE_READ_ONLY = {mode};",
        )

    def require_writable() -> None:
        if read_only:
            raise HTTPException(status_code=403, detail="Catalogue review is read-only")

    @app.get("/api/summary")
    def summary() -> dict[str, Any]:
        return service.summary()

    @app.get("/api/options")
    def options() -> dict[str, list[str]]:
        return service.options()

    @app.get("/api/items")
    def items(
        q: str = Query(default=""),
        catalogue_group: str = Query(default=""),
        neckline: str = Query(default=""),
        sleeve: str = Query(default=""),
        embellishment: str = Query(default=""),
        approval_state: str = Query(default=""),
        image_state: str = Query(default=""),
        limit: int = Query(default=48, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        return service.list_items(
            query=q,
            catalogue_group=catalogue_group,
            neckline=neckline,
            sleeve=sleeve,
            embellishment=embellishment,
            approval_state=approval_state,
            image_state=image_state,
            limit=limit,
            offset=offset,
        )

    @app.get("/api/items/{model_code}/images/{view_type}")
    def item_image(model_code: str, view_type: str) -> Response:
        content, mime_type = service.image(model_code, view_type)
        return Response(content=content, media_type=mime_type)

    @app.patch("/api/items/{model_code}/approval")
    def approval(model_code: str, payload: ApprovalRequest) -> dict[str, Any]:
        require_writable()
        return service.set_approval(model_code, payload.approval_state)

    @app.post("/api/items/{model_code}/reset")
    def reset(model_code: str) -> dict[str, str]:
        require_writable()
        return service.reset_item(model_code)

    @app.delete("/api/items/{model_code}")
    def delete(model_code: str) -> dict[str, str]:
        require_writable()
        return service.delete_item(model_code)

    @app.delete("/api/catalogue")
    def clear_catalogue() -> dict[str, int]:
        require_writable()
        return service.clear_catalogue()

    return app


def main() -> None:
    load_wearo_environment()
    parser = argparse.ArgumentParser(description="Run the temporary blouse catalogue review UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Disable approval, regeneration, deletion, and clear actions",
    )
    args = parser.parse_args()
    database_url = os.environ.get("WEARO_DATABASE_URL", "")
    if not database_url:
        raise SystemExit("WEARO_DATABASE_URL is required")
    engine = create_database_engine(
        database_url,
        application_name="wearo-blouse-catalogue-review",
        pool_size=2,
        pool_timeout_seconds=10,
    )
    blobs = private_blob_store_from_env()
    import uvicorn

    uvicorn.run(create_app(engine, blobs, read_only=args.read_only), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
