from __future__ import annotations

import hashlib
import io
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID, uuid4

from PIL import Image, UnidentifiedImageError
from sqlalchemy import Engine, text

from .image_inputs import ImageInputError, ImageInputPreprocessor, InputRole, detect_image_mime


class MediaRuntimeError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class StoredMedia:
    asset_id: UUID
    account_id: UUID
    purpose: str
    mime_type: str
    size_bytes: int


class PrivateBlobStore(Protocol):
    def put(
        self, key: str, content: bytes, content_type: str = "application/octet-stream"
    ) -> None: ...
    def get(self, key: str) -> bytes | None: ...
    def delete(self, key: str) -> None: ...
    def delete_asset_family(self, key: str) -> None: ...
    def delete_render_preview(self, job_id: UUID) -> None: ...


class FilesystemPrivateBlobStore:
    """Non-public local blob backend for development and single-host beta deployments."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def put(self, key: str, content: bytes, content_type: str = "application/octet-stream") -> None:
        target = self._path(key)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = target.with_suffix(f".{uuid4().hex}.tmp")
        temporary.write_bytes(content)
        temporary.chmod(0o600)
        temporary.replace(target)

    def get(self, key: str) -> bytes | None:
        target = self._path(key)
        try:
            return target.read_bytes()
        except FileNotFoundError:
            return None

    def delete(self, key: str) -> None:
        self.delete_asset_family(key)

    def delete_asset_family(self, key: str) -> None:
        """Delete an original object and every storage-owned derivative of it."""
        target = self._path(key)
        candidates = [target]
        if target.parent.exists():
            candidates.extend(
                child
                for child in target.parent.iterdir()
                if child.is_file() and child.name.startswith(f"{target.name}.")
            )
        for candidate in candidates:
            try:
                candidate.unlink()
            except FileNotFoundError:
                continue

    def delete_render_preview(self, job_id: UUID) -> None:
        self.delete_asset_family(f"private/previews/{job_id.hex}")

    def _path(self, key: str) -> Path:
        if not key.startswith("private/"):
            raise MediaRuntimeError("ASSET_UNAVAILABLE", "Private asset is unavailable.")
        target = (self.root / key).resolve()
        if self.root not in target.parents:
            raise MediaRuntimeError("ASSET_UNAVAILABLE", "Private asset is unavailable.")
        return target


class S3PrivateBlobStore:
    """Private S3 backend used only through authenticated server-side code."""

    def __init__(self, bucket: str, *, region: str | None = None, client: Any | None = None):
        if not bucket:
            raise ValueError("S3 bucket name is required")
        if client is None:
            import boto3

            client = boto3.client("s3", region_name=region)
        self.bucket = bucket
        self.client = client

    def put(self, key: str, content: bytes, content_type: str = "application/octet-stream") -> None:
        self._validate_key(key)
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=content,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )

    def get(self, key: str) -> bytes | None:
        self._validate_key(key)
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except self.client.exceptions.ClientError as error:
            if error.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
                return None
            raise
        body = response["Body"]
        try:
            return bytes(body.read())
        finally:
            body.close()

    def delete(self, key: str) -> None:
        self.delete_asset_family(key)

    def delete_asset_family(self, key: str) -> None:
        self._validate_key(key)
        objects: list[dict[str, str]] = []
        try:
            paginator = self.client.get_paginator("list_object_versions")
            for page in paginator.paginate(Bucket=self.bucket, Prefix=key):
                for collection in ("Versions", "DeleteMarkers"):
                    for item in page.get(collection, ()):
                        candidate = item["Key"]
                        if candidate == key or candidate.startswith(f"{key}."):
                            objects.append({"Key": candidate, "VersionId": item["VersionId"]})
        except self.client.exceptions.ClientError as error:
            error_code = error.response.get("Error", {}).get("Code")
            if error_code not in {"AccessDenied", "Forbidden"}:
                raise OSError("S3 private asset deletion failed") from error
            try:
                self.client.delete_object(Bucket=self.bucket, Key=key)
            except self.client.exceptions.ClientError as delete_error:
                raise OSError("S3 private asset deletion failed") from delete_error
            return
        try:
            for offset in range(0, len(objects), 1000):
                response = self.client.delete_objects(
                    Bucket=self.bucket,
                    Delete={"Objects": objects[offset : offset + 1000]},
                )
                errors = response.get("Errors", ())
                if errors:
                    error_codes = sorted(
                        {
                            str(error.get("Code", "Unknown"))
                            for error in errors
                            if isinstance(error, dict)
                        }
                    )
                    codes = ",".join(error_codes) or "Unknown"
                    raise OSError(
                        "S3 did not delete every object in the private asset family "
                        f"(error_codes={codes})"
                    )
        except self.client.exceptions.ClientError as error:
            raise OSError("S3 private asset deletion failed") from error

    def delete_render_preview(self, job_id: UUID) -> None:
        self.delete_asset_family(f"private/previews/{job_id.hex}")

    @staticmethod
    def _validate_key(key: str) -> None:
        if not key.startswith("private/") or ".." in key.split("/"):
            raise MediaRuntimeError("ASSET_UNAVAILABLE", "Private asset is unavailable.")


def private_blob_store_from_env() -> PrivateBlobStore:
    backend = os.environ.get("WEARO_PRIVATE_STORAGE_BACKEND", "FILESYSTEM").strip().upper()
    if backend == "FILESYSTEM":
        return FilesystemPrivateBlobStore(
            Path(os.environ.get("WEARO_PRIVATE_STORAGE_ROOT", ".wearo-storage"))
        )
    if backend == "S3":
        bucket = os.environ.get("WEARO_PRIVATE_STORAGE_BUCKET", "")
        if not bucket:
            raise RuntimeError("WEARO_PRIVATE_STORAGE_BUCKET is required for the S3 backend")
        return S3PrivateBlobStore(
            bucket, region=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
        )
    raise RuntimeError("WEARO_PRIVATE_STORAGE_BACKEND must be FILESYSTEM or S3")


class PostgresMediaRuntime:
    maximum_bytes = 15 * 1024 * 1024
    automatic_retention_days = {
        "RENDER_RESULT": 30,
        "DESIGN_REFERENCE": 365,
        "DESIGN_RESULT": 365,
    }
    mime_formats = {
        "image/jpeg": "JPEG",
        "image/png": "PNG",
        "image/webp": "WEBP",
    }
    purposes = {
        "PERSON": "PERSON_SOURCE",
        "PRODUCT": "PRODUCT_SOURCE",
        "DESIGN_REFERENCE": "DESIGN_REFERENCE",
    }

    def __init__(
        self,
        engine: Engine,
        blobs: PrivateBlobStore,
        preprocessor: ImageInputPreprocessor | None = None,
    ) -> None:
        self.engine = engine
        self.blobs = blobs
        self.preprocessor = preprocessor or ImageInputPreprocessor()

    def store(
        self, account_id: UUID, *, kind: str, content: bytes, content_type: str
    ) -> StoredMedia:
        if kind not in self.purposes:
            raise MediaRuntimeError("UNSUPPORTED_IMAGE", "Upload a JPEG, PNG, or WebP image.")
        return self._store(account_id, self.purposes[kind], content, content_type)

    def store_result(self, account_id: UUID, content: bytes, content_type: str) -> UUID:
        return self._store(account_id, "RENDER_RESULT", content, content_type).asset_id

    def store_design_result(
        self, account_id: UUID, content: bytes, content_type: str
    ) -> StoredMedia:
        return self._store(account_id, "DESIGN_RESULT", content, content_type)

    def store_business_logo(
        self, account_id: UUID, content: bytes, content_type: str
    ) -> StoredMedia:
        if len(content) > 2 * 1024 * 1024:
            raise MediaRuntimeError("INVALID_IMAGE_SIZE", "Upload a company logo under 2 MB.")
        return self._store(account_id, "BUSINESS_LOGO", content, content_type)

    def store_advertisement(
        self, account_id: UUID, content: bytes, content_type: str
    ) -> StoredMedia:
        if len(content) > 5 * 1024 * 1024:
            raise MediaRuntimeError(
                "INVALID_IMAGE_SIZE", "Advertisement images must be under 5 MB."
            )
        return self._store(account_id, "ADVERTISEMENT", content, content_type)

    def store_smart_ad(self, account_id: UUID, content: bytes, content_type: str) -> StoredMedia:
        if len(content) > 5 * 1024 * 1024:
            raise MediaRuntimeError("INVALID_IMAGE_SIZE", "SmartAds images must be under 5 MB.")
        return self._store(account_id, "SMART_AD", content, content_type)

    def _store(
        self, account_id: UUID, purpose: str, content: bytes, content_type: str
    ) -> StoredMedia:
        normalized_type = content_type.split(";", maxsplit=1)[0].strip().lower()
        if normalized_type not in self.mime_formats:
            raise MediaRuntimeError("UNSUPPORTED_IMAGE", "Upload a JPEG, PNG, or WebP image.")
        if not content or len(content) > self.maximum_bytes:
            raise MediaRuntimeError("INVALID_IMAGE_SIZE", "Upload an image under 15 MB.")
        try:
            with Image.open(io.BytesIO(content)) as image:
                if image.format != self.mime_formats[normalized_type]:
                    raise UnidentifiedImageError
                width, height = image.size
                if width < 64 or height < 64 or width * height > 40_000_000:
                    raise UnidentifiedImageError
                image.load()
        except (UnidentifiedImageError, OSError, ValueError):
            raise MediaRuntimeError(
                "INVALID_IMAGE_CONTENT", "The uploaded file is not a safe supported image."
            ) from None

        digest = hashlib.sha256(content).hexdigest()
        if purpose in {*self.purposes.values(), "BUSINESS_LOGO"}:
            with self.engine.connect() as connection:
                existing = connection.execute(
                    text(
                        """
                        SELECT asset_id, object_key, mime_type
                        FROM media_assets
                        WHERE account_id = :account
                          AND purpose = :purpose
                          AND content_hash = :hash
                          AND deletion_state = 'RETAINED'
                          AND (delete_after IS NULL OR delete_after > now())
                        ORDER BY created_at DESC
                        LIMIT 1
                        """
                    ),
                    {"account": account_id, "purpose": purpose, "hash": digest},
                ).one_or_none()
            if existing is not None and self.blobs.get(existing.object_key) == content:
                if purpose in self.automatic_retention_days:
                    with self.engine.begin() as connection:
                        connection.execute(
                            text(
                                """UPDATE media_assets
                                   SET retention_state='EXPIRING',
                                       delete_after=:delete_after,
                                       updated_at=now()
                                   WHERE asset_id=:asset AND account_id=:account
                                     AND deletion_state='RETAINED'"""
                            ),
                            {
                                "asset": existing.asset_id,
                                "account": account_id,
                                "delete_after": datetime.now(UTC)
                                + timedelta(days=self.automatic_retention_days[purpose]),
                            },
                        )
                return StoredMedia(
                    asset_id=existing.asset_id,
                    account_id=account_id,
                    purpose=purpose,
                    mime_type=existing.mime_type,
                    size_bytes=len(content),
                )

        asset_id = uuid4()
        purpose_prefix = {
            "PERSON_SOURCE": "person-sources",
            "PRODUCT_SOURCE": "product-sources",
            "RENDER_RESULT": "render-results",
            "BUSINESS_LOGO": "business-logos",
            "ADVERTISEMENT": "advertisements",
            "SMART_AD": "smart-ads",
            "DESIGN_REFERENCE": "design-references",
            "DESIGN_RESULT": "design-results",
        }[purpose]
        object_key = f"private/accounts/{account_id.hex}/{purpose_prefix}/{asset_id.hex}"
        self.blobs.put(object_key, content, normalized_type)
        try:
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        """
                        INSERT INTO media_assets
                            (
                                asset_id,
                                account_id,
                                object_key,
                                content_hash,
                                mime_type,
                                purpose,
                                retention_state,
                                delete_after
                            )
                        VALUES
                            (
                                :asset,
                                :account,
                                :key,
                                :hash,
                                :mime,
                                :purpose,
                                :retention_state,
                                :delete_after
                            )
                        """
                    ),
                    {
                        "asset": asset_id,
                        "account": account_id,
                        "key": object_key,
                        "hash": digest,
                        "mime": normalized_type,
                        "purpose": purpose,
                        "retention_state": (
                            "EXPIRING" if purpose in self.automatic_retention_days else "ACTIVE"
                        ),
                        "delete_after": (
                            datetime.now(UTC)
                            + timedelta(days=self.automatic_retention_days[purpose])
                            if purpose in self.automatic_retention_days
                            else None
                        ),
                    },
                )
        except Exception:
            self.blobs.delete(object_key)
            raise
        return StoredMedia(
            asset_id=asset_id,
            account_id=account_id,
            purpose=purpose,
            mime_type=normalized_type,
            size_bytes=len(content),
        )

    def read_owned(self, asset_id: UUID, account_id: UUID) -> tuple[bytes, str]:
        object_key, content_hash, mime_type = self._owned_metadata(asset_id, account_id)
        return self._verified_blob(object_key, content_hash), mime_type

    def read_prepared(self, asset_id: UUID, account_id: UUID, role: InputRole) -> tuple[bytes, str]:
        object_key, content_hash, mime_type = self._owned_metadata(asset_id, account_id)
        cache_key = f"{object_key}.prepared-{self.preprocessor.version}-{role.lower()}"
        cached = self.blobs.get(cache_key)
        if cached is not None:
            cached_type = detect_image_mime(cached)
            if cached_type is not None:
                return cached, cached_type
        content = self._verified_blob(object_key, content_hash)
        try:
            prepared = self.preprocessor.prepare(content, mime_type, role)
        except ImageInputError:
            raise MediaRuntimeError(
                "INVALID_IMAGE_CONTENT", "The uploaded file is not a safe supported image."
            ) from None
        self.blobs.put(cache_key, prepared.content, prepared.mime_type)
        return prepared.content, prepared.mime_type

    def store_progressive_preview(self, job_id: UUID, content: bytes) -> None:
        if detect_image_mime(content) is None:
            raise MediaRuntimeError("INVALID_IMAGE_CONTENT", "Invalid progressive preview.")
        self.blobs.put(
            f"private/previews/{job_id.hex}", content, detect_image_mime(content) or "image/jpeg"
        )

    def read_progressive_preview(self, job_id: UUID) -> tuple[bytes, str] | None:
        content = self.blobs.get(f"private/previews/{job_id.hex}")
        if content is None:
            return None
        mime_type = detect_image_mime(content)
        return (content, mime_type) if mime_type is not None else None

    def read_original(self, asset_id: UUID, account_id: UUID) -> tuple[bytes, str]:
        object_key, content_hash, mime_type = self._owned_metadata(asset_id, account_id)
        if mime_type not in self.mime_formats:
            raise MediaRuntimeError("ASSET_UNAVAILABLE", "Private asset is unavailable.")
        return self._verified_blob(object_key, content_hash), mime_type

    def clear_progressive_preview(self, job_id: UUID) -> None:
        self.blobs.delete(f"private/previews/{job_id.hex}")

    def _owned_metadata(self, asset_id: UUID, account_id: UUID) -> tuple[str, str, str]:
        with self.engine.connect() as connection:
            row = connection.execute(
                text(
                    """
                    SELECT object_key, content_hash, mime_type
                    FROM media_assets
                    WHERE asset_id = :asset
                      AND account_id = :account
                      AND deletion_state = 'RETAINED'
                    """
                ),
                {"asset": asset_id, "account": account_id},
            ).one_or_none()
        if row is None:
            raise MediaRuntimeError("ASSET_UNAVAILABLE", "Private asset is unavailable.")
        return row.object_key, row.content_hash, row.mime_type

    def _verified_blob(self, object_key: str, content_hash: str) -> bytes:
        content = self.blobs.get(object_key)
        if content is None or not hashlib.sha256(content).hexdigest() == content_hash:
            raise MediaRuntimeError("ASSET_UNAVAILABLE", "Private asset is unavailable.")
        return content
