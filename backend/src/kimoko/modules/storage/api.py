"""Facade of module `storage`: the only entry point for other modules (ARCHITECTURE.md §6.3).

- Object store port and S3 adapter (E3.1b): `ObjectStore`, `S3ObjectStore`, `object_store`
  (built from the process settings);
- file vocabulary and content-addressed keys: `Bucket`, `FileRole`, `ScanState`, `content_key`;
- `FileService`: records a stored file in `app.file_object`; `FileRecord` is its DTO.
"""

from __future__ import annotations

from kimoko.core.config import ApiSettings, WorkerSettings
from kimoko.modules.storage.domain.keys import (
    Bucket,
    FileRole,
    ScanState,
    content_key,
    is_sha256,
    is_valid_key,
)
from kimoko.modules.storage.domain.object_store import (
    ObjectExistsError,
    ObjectInfo,
    ObjectNotFoundError,
    ObjectStore,
)
from kimoko.modules.storage.providers.s3 import S3ObjectStore
from kimoko.modules.storage.repositories.files import FileRecord
from kimoko.modules.storage.services.files import FileService

__all__ = [
    "Bucket",
    "FileRecord",
    "FileRole",
    "FileService",
    "ObjectExistsError",
    "ObjectInfo",
    "ObjectNotFoundError",
    "ObjectStore",
    "S3ObjectStore",
    "ScanState",
    "content_key",
    "is_sha256",
    "is_valid_key",
    "object_store",
]


def object_store(settings: ApiSettings | WorkerSettings) -> S3ObjectStore:
    """The private store with the service account of the process (`svc-private`)."""
    return S3ObjectStore(
        endpoint=str(settings.s3_endpoint).rstrip("/"),
        presign_endpoint=str(settings.s3_presign_endpoint).rstrip("/"),
        buckets={
            Bucket.WORKING: settings.kimoko_storage_bucket_working,
            Bucket.ARCHIVE: settings.kimoko_storage_bucket_archive,
            Bucket.DERIVATIVES: settings.kimoko_storage_bucket_derivatives,
        },
        access_key=settings.s3_private_access_key_file.get_secret_value().strip(),
        secret_key=settings.s3_private_secret_key_file.get_secret_value().strip(),
    )
