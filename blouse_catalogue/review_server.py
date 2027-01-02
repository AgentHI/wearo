from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel
from sqlalchemy import Engine, text

from apps.api.wearo_api.database import create_database_engine
from apps.api.wearo_api.environment import load_wearo_environment
from apps.api.wearo_api.media_runtime import PrivateBlobStore, private_blob_store_from_env

UI_PATH = Path(__file__).with_name("review_ui.html")
VIEW_TYPES = ("SHEET",)
MAX_GENERATION_COUNT = 1000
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
ITEMS_QUERY = """
    SELECT item_id, model_code, generation_batch, title, catalogue_group, silhouette,
        neckline, sleeve, back_style, embellishment, recommended_fabrics, colourway,
        search_terms, attributes, approval_state, image_state, generation_model,
        generation_metadata
    FROM blouse_catalogue_items
    WHERE (:search_term_0 = '' OR (model_code ILIKE :search_term_0 OR title ILIKE :search_term_0
        OR colourway::text ILIKE :search_term_0 OR search_terms::text ILIKE :search_term_0))
        AND (:search_term_1 = '' OR (model_code ILIKE :search_term_1 OR title ILIKE :search_term_1
            OR colourway::text ILIKE :search_term_1 OR search_terms::text ILIKE :search_term_1))
        AND (:search_term_2 = '' OR (model_code ILIKE :search_term_2 OR title ILIKE :search_term_2
            OR colourway::text ILIKE :search_term_2 OR search_terms::text ILIKE :search_term_2))
        AND (:search_term_3 = '' OR (model_code ILIKE :search_term_3 OR title ILIKE :search_term_3
            OR colourway::text ILIKE :search_term_3 OR search_terms::text ILIKE :search_term_3))
        AND (:search_term_4 = '' OR (model_code ILIKE :search_term_4 OR title ILIKE :search_term_4
            OR colourway::text ILIKE :search_term_4 OR search_terms::text ILIKE :search_term_4))
        AND (:search_term_5 = '' OR (model_code ILIKE :search_term_5 OR title ILIKE :search_term_5
            OR colourway::text ILIKE :search_term_5 OR search_terms::text ILIKE :search_term_5))
        AND (:search_term_6 = '' OR (model_code ILIKE :search_term_6 OR title ILIKE :search_term_6
            OR colourway::text ILIKE :search_term_6 OR search_terms::text ILIKE :search_term_6))
        AND (:search_term_7 = '' OR (model_code ILIKE :search_term_7 OR title ILIKE :search_term_7
            OR colourway::text ILIKE :search_term_7 OR search_terms::text ILIKE :search_term_7))
        AND (:catalogue_group = '' OR catalogue_group = :catalogue_group)
        AND (:neckline = '' OR neckline = :neckline)
        AND (:sleeve = '' OR sleeve = :sleeve)
        AND (:embellishment = '' OR embellishment = :embellishment)
        AND (:approval_state = '' OR approval_state = :approval_state)
        AND (:image_state = '' OR image_state = :image_state)
        AND (:model_start = 0 OR CAST(SUBSTRING(model_code FROM 4) AS integer) >= :model_start)
        AND (:model_end = 0 OR CAST(SUBSTRING(model_code FROM 4) AS integer) <= :model_end)
    ORDER BY model_code LIMIT :limit OFFSET :offset
"""
COUNT_QUERY = """
    SELECT count(*)
    FROM blouse_catalogue_items
    WHERE (:search_term_0 = '' OR (model_code ILIKE :search_term_0 OR title ILIKE :search_term_0
        OR colourway::text ILIKE :search_term_0 OR search_terms::text ILIKE :search_term_0))
        AND (:search_term_1 = '' OR (model_code ILIKE :search_term_1 OR title ILIKE :search_term_1
            OR colourway::text ILIKE :search_term_1 OR search_terms::text ILIKE :search_term_1))
        AND (:search_term_2 = '' OR (model_code ILIKE :search_term_2 OR title ILIKE :search_term_2
            OR colourway::text ILIKE :search_term_2 OR search_terms::text ILIKE :search_term_2))
        AND (:search_term_3 = '' OR (model_code ILIKE :search_term_3 OR title ILIKE :search_term_3
            OR colourway::text ILIKE :search_term_3 OR search_terms::text ILIKE :search_term_3))
        AND (:search_term_4 = '' OR (model_code ILIKE :search_term_4 OR title ILIKE :search_term_4
            OR colourway::text ILIKE :search_term_4 OR search_terms::text ILIKE :search_term_4))
        AND (:search_term_5 = '' OR (model_code ILIKE :search_term_5 OR title ILIKE :search_term_5
            OR colourway::text ILIKE :search_term_5 OR search_terms::text ILIKE :search_term_5))
        AND (:search_term_6 = '' OR (model_code ILIKE :search_term_6 OR title ILIKE :search_term_6
            OR colourway::text ILIKE :search_term_6 OR search_terms::text ILIKE :search_term_6))
        AND (:search_term_7 = '' OR (model_code ILIKE :search_term_7 OR title ILIKE :search_term_7
            OR colourway::text ILIKE :search_term_7 OR search_terms::text ILIKE :search_term_7))
        AND (:catalogue_group = '' OR catalogue_group = :catalogue_group)
        AND (:neckline = '' OR neckline = :neckline)
        AND (:sleeve = '' OR sleeve = :sleeve)
        AND (:embellishment = '' OR embellishment = :embellishment)
        AND (:approval_state = '' OR approval_state = :approval_state)
        AND (:image_state = '' OR image_state = :image_state)
        AND (:model_start = 0 OR CAST(SUBSTRING(model_code FROM 4) AS integer) >= :model_start)
        AND (:model_end = 0 OR CAST(SUBSTRING(model_code FROM 4) AS integer) <= :model_end)
"""


class ApprovalRequest(BaseModel):
    approval_state: Literal["APPROVED", "REJECTED"]


class GenerationRequest(BaseModel):
    count: int


@dataclass
class GenerationJob:
    job_id: UUID
    requested_count: int
    status: str = "QUEUED"
    completed_count: int = 0
    return_code: int | None = None
    output: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None

    def payload(self) -> dict[str, Any]:
        return {
            "job_id": str(self.job_id),
            "requested_count": self.requested_count,
            "completed_count": self.completed_count,
            "status": self.status,
            "return_code": self.return_code,
            "output": self.output,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }


class GenerationJobManager:
    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wearo-catalogue")
        self.jobs: dict[UUID, GenerationJob] = {}
        self.lock = threading.Lock()

    def start(self, count: int) -> dict[str, Any]:
        with self.lock:
            active = next(
                (
                    job
                    for job in reversed(list(self.jobs.values()))
                    if job.status in {"QUEUED", "RUNNING"}
                ),
                None,
            )
            if active is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Generation job {active.job_id} is already running",
                )
            job = GenerationJob(job_id=uuid4(), requested_count=count)
            self.jobs[job.job_id] = job
            self.executor.submit(self._run, job.job_id)
            return job.payload()

    def get(self, job_id: UUID) -> dict[str, Any]:
        with self.lock:
            job = self.jobs.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail="Generation job not found")
            return job.payload()

    def _run(self, job_id: UUID) -> None:
        with self.lock:
            job = self.jobs[job_id]
            job.status = "RUNNING"
            job.started_at = datetime.now(UTC)
        command = [
            sys.executable,
            "-u",
            "-m",
            "blouse_catalogue.generate_images",
            "--batch-size",
            str(job.requested_count),
            "--limit",
            str(job.requested_count),
        ]
        try:
            process = subprocess.Popen(  # noqa: S603
                command,
                cwd=self.project_root,
                env=os.environ.copy(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            if process.stdout is None:
                raise RuntimeError("Catalogue generation process did not expose output")
            for line in process.stdout:
                with self.lock:
                    job.output = f"{job.output}{line}"[-12000:]
                    if line.startswith("BL-") and ": {" in line:
                        job.completed_count += 1
            return_code = process.wait()
            with self.lock:
                job.return_code = return_code
                job.status = "SUCCEEDED" if return_code == 0 else "FAILED"
        except (OSError, RuntimeError) as error:
            with self.lock:
                job.return_code = -1
                job.status = "FAILED"
                job.output = f"{job.output}{error}\n"[-12000:]
        finally:
            with self.lock:
                self.jobs[job_id].finished_at = datetime.now(UTC)

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)


SEARCH_FILTER_MAPPINGS = (
    ("three quarter sleeves", "sleeve", "THREE_QUARTER"),
    ("three quarter sleeve", "sleeve", "THREE_QUARTER"),
    ("cold shoulder sleeves", "sleeve", "COLD_SHOULDER"),
    ("cold shoulder sleeve", "sleeve", "COLD_SHOULDER"),
    ("off shoulder neck", "neckline", "OFF_SHOULDER"),
    ("one shoulder neck", "neckline", "ONE_SHOULDER"),
    ("thread embroidery", "embellishment", "THREAD"),
    ("thread work", "embellishment", "THREAD"),
    ("mirror work", "embellishment", "MIRROR"),
    ("pearl bead work", "embellishment", "PEARL_BEAD"),
    ("pearl and bead work", "embellishment", "PEARL_BEAD"),
    ("lace applique", "embellishment", "LACE_APPLIQUE"),
    ("plain piping", "embellishment", "PLAIN_PIPING"),
    ("contrast piping", "embellishment", "PLAIN_PIPING"),
    ("round neckline", "neckline", "ROUND"),
    ("round neck", "neckline", "ROUND"),
    ("u neckline", "neckline", "U"),
    ("u neck", "neckline", "U"),
    ("v neckline", "neckline", "V"),
    ("v neck", "neckline", "V"),
    ("square neckline", "neckline", "SQUARE"),
    ("square neck", "neckline", "SQUARE"),
    ("sweetheart neckline", "neckline", "SWEETHEART"),
    ("sweetheart neck", "neckline", "SWEETHEART"),
    ("boat neckline", "neckline", "BOAT"),
    ("boat neck", "neckline", "BOAT"),
    ("high neckline", "neckline", "HIGH"),
    ("high neck", "neckline", "HIGH"),
    ("collar neckline", "neckline", "COLLAR"),
    ("collar neck", "neckline", "COLLAR"),
    ("halter neckline", "neckline", "HALTER"),
    ("halter neck", "neckline", "HALTER"),
    ("off shoulder", "neckline", "OFF_SHOULDER"),
    ("scoop neck", "neckline", "SCOOP"),
    ("keyhole neck", "neckline", "KEYHOLE"),
    ("one shoulder", "neckline", "ONE_SHOULDER"),
    ("notch neck", "neckline", "NOTCH"),
    ("sleeveless", "sleeve", "SLEEVELESS"),
    ("cap sleeves", "sleeve", "CAP"),
    ("cap sleeve", "sleeve", "CAP"),
    ("short sleeves", "sleeve", "SHORT"),
    ("short sleeve", "sleeve", "SHORT"),
    ("elbow sleeves", "sleeve", "ELBOW"),
    ("elbow sleeve", "sleeve", "ELBOW"),
    ("full sleeves", "sleeve", "FULL"),
    ("full sleeve", "sleeve", "FULL"),
    ("puff sleeves", "sleeve", "PUFF"),
    ("puff sleeve", "sleeve", "PUFF"),
    ("bell sleeves", "sleeve", "BELL"),
    ("bell sleeve", "sleeve", "BELL"),
    ("sheer sleeves", "sleeve", "SHEER"),
    ("sheer sleeve", "sleeve", "SHEER"),
    ("bishop sleeves", "sleeve", "BISHOP"),
    ("bishop sleeve", "sleeve", "BISHOP"),
    ("flutter sleeves", "sleeve", "FLUTTER"),
    ("flutter sleeve", "sleeve", "FLUTTER"),
    ("kimono sleeves", "sleeve", "KIMONO"),
    ("kimono sleeve", "sleeve", "KIMONO"),
    ("raglan sleeves", "sleeve", "RAGLAN"),
    ("raglan sleeve", "sleeve", "RAGLAN"),
    ("lantern sleeves", "sleeve", "LANTERN"),
    ("lantern sleeve", "sleeve", "LANTERN"),
    ("printed", "embellishment", "PRINTED"),
    ("brocade", "embellishment", "BROCADE"),
    ("zari", "embellishment", "ZARI"),
    ("zardozi", "embellishment", "ZARDOZI"),
    ("aari maggam", "embellishment", "AARI_MAGGAM"),
    ("maggam", "embellishment", "AARI_MAGGAM"),
    ("sequins", "embellishment", "SEQUIN"),
    ("sequin", "embellishment", "SEQUIN"),
    ("pearl work", "embellishment", "PEARL_BEAD"),
    ("temple embroidery", "embellishment", "TEMPLE"),
    ("temple work", "embellishment", "TEMPLE"),
    ("lace applique", "embellishment", "LACE_APPLIQUE"),
    ("plain blouse", "embellishment", "PLAIN"),
    ("plain", "embellishment", "PLAIN"),
    ("wedding", "catalogue_group", "WEDDING_BRIDAL"),
    ("bridal", "catalogue_group", "WEDDING_BRIDAL"),
    ("festive", "catalogue_group", "FESTIVE_EMBROIDERED"),
    ("everyday", "catalogue_group", "CLASSIC_EVERYDAY"),
    ("classic", "catalogue_group", "CLASSIC_EVERYDAY"),
    ("heritage", "catalogue_group", "SILK_HERITAGE"),
    ("silk heritage", "catalogue_group", "SILK_HERITAGE"),
    ("silk", "catalogue_group", "SILK_HERITAGE"),
    ("contemporary", "catalogue_group", "CONTEMPORARY_STATEMENT"),
    ("modern", "catalogue_group", "CONTEMPORARY_STATEMENT"),
    ("statement", "catalogue_group", "CONTEMPORARY_STATEMENT"),
)

SEARCH_STOP_WORDS = {
    "a",
    "an",
    "and",
    "blouse",
    "blouses",
    "design",
    "designs",
    "find",
    "for",
    "look",
    "looking",
    "me",
    "please",
    "saree",
    "sarees",
    "show",
    "style",
    "styles",
    "the",
    "want",
    "with",
}


def _normalize_search_query(query: str) -> str:
    return " ".join(re.sub(r"[-_/]+", " ", query.casefold()).split())


def parse_search_filters(query: str) -> dict[str, str]:
    normalized = _normalize_search_query(query)
    filters: dict[str, str] = {}
    for phrase, field, value in SEARCH_FILTER_MAPPINGS:
        if re.search(rf"\b{re.escape(phrase)}\b", normalized):
            filters[field] = value
    return filters


def search_terms(query: str) -> list[str]:
    normalized = _normalize_search_query(query)
    for phrase, _, _ in SEARCH_FILTER_MAPPINGS:
        normalized = re.sub(rf"\b{re.escape(phrase)}\b", " ", normalized)
    return [
        term
        for term in normalized.split()
        if term not in SEARCH_STOP_WORDS and len(term) > 1
    ]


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
        model_start: int | None,
        model_end: int | None,
        limit: int,
        offset: int,
    ) -> dict[str, Any]:
        if model_start is not None and model_end is not None and model_start > model_end:
            raise HTTPException(status_code=422, detail="model_start must not exceed model_end")
        interpreted = parse_search_filters(query)
        filters = {
            "catalogue_group": catalogue_group or interpreted.get("catalogue_group", ""),
            "neckline": neckline or interpreted.get("neckline", ""),
            "sleeve": sleeve or interpreted.get("sleeve", ""),
            "embellishment": embellishment or interpreted.get("embellishment", ""),
        }
        parameters = {
            **filters,
            "approval_state": approval_state,
            "image_state": image_state,
            "limit": min(limit, 100),
            "offset": max(offset, 0),
            "model_start": model_start or 0,
            "model_end": model_end or 0,
        }
        parameters.update({f"search_term_{index}": "" for index in range(8)})
        for index, term in enumerate(search_terms(query)[:8]):
            parameters[f"search_term_{index}"] = f"%{term}%"
        statement = text(ITEMS_QUERY)
        count_statement = text(COUNT_QUERY)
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


def create_app(
    engine: Engine,
    blobs: PrivateBlobStore,
    *,
    read_only: bool = False,
    allow_generation: bool = False,
) -> FastAPI:
    service = CatalogueReviewService(engine, blobs)
    generation_jobs = GenerationJobManager(Path(__file__).resolve().parents[1])

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            generation_jobs.shutdown()

    app = FastAPI(title="Wearo temporary blouse catalogue review", lifespan=lifespan)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        html = UI_PATH.read_text(encoding="utf-8")
        mode = "true" if read_only else "false"
        generation_mode = "true" if allow_generation else "false"
        return html.replace(
            "window.WEARO_CATALOGUE_READ_ONLY = false;",
            f"window.WEARO_CATALOGUE_READ_ONLY = {mode};",
        ).replace(
            "window.WEARO_CATALOGUE_GENERATION_ENABLED = false;",
            f"window.WEARO_CATALOGUE_GENERATION_ENABLED = {generation_mode};",
        )

    def require_writable() -> None:
        if read_only:
            raise HTTPException(status_code=403, detail="Catalogue review is read-only")

    def require_generation() -> None:
        if not allow_generation:
            raise HTTPException(status_code=403, detail="Background generation is disabled")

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
        model_start: int | None = Query(default=None, ge=1),
        model_end: int | None = Query(default=None, ge=1),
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
            model_start=model_start,
            model_end=model_end,
            limit=limit,
            offset=offset,
        )

    @app.get("/api/items/{model_code}/images/{view_type}")
    def item_image(model_code: str, view_type: str) -> Response:
        content, mime_type = service.image(model_code, view_type)
        return Response(content=content, media_type=mime_type)

    @app.post("/api/generation", status_code=202)
    def start_generation(payload: GenerationRequest) -> dict[str, Any]:
        require_generation()
        if not 1 <= payload.count <= MAX_GENERATION_COUNT:
            raise HTTPException(
                status_code=422,
                detail=f"Count must be between 1 and {MAX_GENERATION_COUNT}",
            )
        return generation_jobs.start(payload.count)

    @app.get("/api/generation/{job_id}")
    def generation_status(job_id: UUID) -> dict[str, Any]:
        return generation_jobs.get(job_id)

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
    parser.add_argument(
        "--allow-generation",
        action="store_true",
        help="Allow the UI to start one background image-generation set at a time",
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

    uvicorn.run(
        create_app(
            engine,
            blobs,
            read_only=args.read_only,
            allow_generation=args.allow_generation,
        ),
        host=args.host,
        port=args.port,
    )


if __name__ == "__main__":
    main()
