"""Facade of module `storage`: the only entry point for other modules (ARCHITECTURE.md §6.3).

- Object store port and S3 adapter (E3.1b): `ObjectStore`, `S3ObjectStore`, `object_store`
  (built from the process settings);
- file vocabulary and content-addressed keys: `Bucket`, `FileRole`, `ScanState`, `content_key`;
- envelope encryption (E3.2): `encrypt_stream`/`decrypt_stream` (container of
  `docs/storage-format.md`), `KeyProvider` and `key_provider(settings)` (OpenBao or local);
- `FileService`: records a stored file in `app.file_object`; `FileRecord` is its DTO.
"""

from __future__ import annotations

from kimoko.core.config import ApiSettings, WorkerSettings
from kimoko.modules.storage.domain.envelope import (
    DEK_BYTES,
    EnvelopeError,
    decrypt_stream,
    encrypt_stream,
    encrypted_size,
)
from kimoko.modules.storage.domain.keys import (
    Bucket,
    FileRole,
    ScanState,
    content_key,
    is_sha256,
    is_valid_key,
)
from kimoko.modules.storage.domain.keys_provider import DataKey, KeyProvider, KeyProviderError
from kimoko.modules.storage.domain.object_store import (
    ObjectExistsError,
    ObjectInfo,
    ObjectNotFoundError,
    ObjectStore,
)
from kimoko.modules.storage.domain.uploads import (
    UploadPurpose,
    allowed_media_types,
    file_limit,
    part_size_for,
    validate_announcement,
)
from kimoko.modules.storage.providers.local_keys import LocalKeyProvider
from kimoko.modules.storage.providers.openbao_keys import OpenBaoKeyProvider
from kimoko.modules.storage.providers.s3 import S3ObjectStore
from kimoko.modules.storage.repositories.files import FileRecord
from kimoko.modules.storage.services.files import FileService
from kimoko.modules.storage.services.organization_keys import OrganizationKeys

__all__ = [
    "DEK_BYTES",
    "Bucket",
    "DataKey",
    "EnvelopeError",
    "FileRecord",
    "FileRole",
    "FileService",
    "KeyProvider",
    "KeyProviderError",
    "LocalKeyProvider",
    "ObjectExistsError",
    "ObjectInfo",
    "ObjectNotFoundError",
    "ObjectStore",
    "OpenBaoKeyProvider",
    "OrganizationKeys",
    "S3ObjectStore",
    "ScanState",
    "UploadPurpose",
    "allowed_media_types",
    "content_key",
    "decrypt_stream",
    "encrypt_stream",
    "encrypted_size",
    "file_limit",
    "is_sha256",
    "is_valid_key",
    "key_provider",
    "object_store",
    "part_size_for",
    "validate_announcement",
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


def key_provider(settings: ApiSettings | WorkerSettings) -> KeyProvider:
    """OpenBao transit, or `LocalKeyProvider` in dev and pilot (`KEY_PROVIDER`, SEC-05)."""
    if settings.key_provider == "openbao":
        # The settings validator guarantees both.
        assert settings.openbao_addr is not None
        assert settings.openbao_token_file is not None
        return OpenBaoKeyProvider(
            str(settings.openbao_addr), settings.openbao_token_file.get_secret_value().strip()
        )
    assert settings.local_master_key_file is not None
    return LocalKeyProvider(settings.local_master_key_file.get_secret_value().strip().encode())
