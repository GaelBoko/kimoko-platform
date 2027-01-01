"""Facade of module `storage`: the only entry point for other modules (ARCHITECTURE.md §6.3).

- Object store port and S3 adapter (E3.1b): `ObjectStore`, `S3ObjectStore`, `object_store`
  (built from the process settings);
- file vocabulary and content-addressed keys: `Bucket`, `FileRole`, `ScanState`, `content_key`;
- envelope encryption (E3.2): `encrypt_stream`/`decrypt_stream` (container of
  `docs/storage-format.md`), `KeyProvider` and `key_provider(settings)` (OpenBao or local);
- `FileDownloads` (E3.5): signed 60 s download links for private files, decrypted as a stream;
- `FixityService` (E3.6): targeted integrity check of one object, `fixity_check` + journal; per
  copy since E13.2a (`PRIMARY`, `REPLICA`), the replica read by `replica_store(settings)` with the
  read-only account `svc-fixity-reader` (ADR 0092); `FixityFailed` for the alert;
- `OrphanSweep` and `archive_sweeper(settings)` (E5.7a): the purge of the unreferenced objects
  of the archive, the only code holding the account that may delete there;
- `WorkingPurge` (E5.7b): removes the files of `working` that nothing needs, through the port
  `FileUse`; `hold_file` locks a file about to be attached;
- `EncryptedReader` (E13.4b): a stored file read in clear at any position, nothing on disk;
- `FileService`: records a stored file in `app.file_object`; `FileRecord` is its DTO.

E11.3b1: `object_store` and `key_provider` take any settings with the right attributes
(`PrivateStorageSettings`, `KeySettings`), so that `worker-publisher` passes its own without this
module naming `PublisherSettings` (rule `publisher-only`).

E12.4c: `PageKeyShredding` erases the key of a withdrawn page (`storage.on_page_withdrawn`),
`PageCryptoShredded` announces it, `page_key_shredded` says whether it happened (ADR 0091).
"""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import SecretStr

from kimoko.core.config import WorkerSettings
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.storage.domain.envelope import (
    DEK_BYTES,
    EnvelopeError,
    decrypt_stream,
    encrypt_stream,
    encrypted_size,
    plaintext_size,
)
from kimoko.modules.storage.domain.keys import (
    Bucket,
    FileRole,
    ScanState,
    content_key,
    is_sha256,
    is_valid_key,
    object_context,
)
from kimoko.modules.storage.domain.keys_provider import DataKey, KeyProvider, KeyProviderError
from kimoko.modules.storage.domain.object_store import (
    ObjectExistsError,
    ObjectInfo,
    ObjectNotFoundError,
    ObjectStore,
    UploadedPart,
)
from kimoko.modules.storage.domain.orphans import TooManyOrphansError
from kimoko.modules.storage.events import FixityFailed, PageCryptoShredded
from kimoko.modules.storage.providers.local_keys import LocalKeyProvider
from kimoko.modules.storage.providers.openbao_keys import OpenBaoKeyProvider
from kimoko.modules.storage.providers.s3 import S3ObjectStore
from kimoko.modules.storage.providers.s3_sweeper import S3ArchiveSweeper
from kimoko.modules.storage.repositories.files import FileRecord
from kimoko.modules.storage.services.downloads import DownloadLink, FileDownloads, OpenedFile
from kimoko.modules.storage.services.encrypted_reader import EncryptedReader
from kimoko.modules.storage.services.files import FileService, file_records, hold_file
from kimoko.modules.storage.services.fixity import (
    PRIMARY,
    REPLICA,
    FixityOutcome,
    FixityService,
    UnsupportedEncryptionError,
)
from kimoko.modules.storage.services.organization_keys import OrganizationKeys
from kimoko.modules.storage.services.orphan_sweep import OrphanSweep
from kimoko.modules.storage.services.page_keys import PageKeys, PageKeyShredding, page_key_shredded
from kimoko.modules.storage.services.working_purge import FileUse, WorkingPurge

__all__ = [
    "DEK_BYTES",
    "PRIMARY",
    "REPLICA",
    "Bucket",
    "DataKey",
    "DownloadLink",
    "EncryptedReader",
    "EnvelopeError",
    "FileDownloads",
    "FileRecord",
    "FileRole",
    "FileService",
    "FileUse",
    "FixityFailed",
    "FixityOutcome",
    "FixityService",
    "KeyProvider",
    "KeyProviderError",
    "KeySettings",
    "LocalKeyProvider",
    "ObjectExistsError",
    "ObjectInfo",
    "ObjectNotFoundError",
    "ObjectStore",
    "OpenBaoKeyProvider",
    "OpenedFile",
    "OrganizationKeys",
    "OrphanSweep",
    "PageCryptoShredded",
    "PageKeyShredding",
    "PageKeys",
    "PrivateStorageSettings",
    "S3ArchiveSweeper",
    "S3ObjectStore",
    "ScanState",
    "TooManyOrphansError",
    "UnsupportedEncryptionError",
    "UploadedPart",
    "WorkingPurge",
    "archive_sweeper",
    "content_key",
    "decrypt_stream",
    "encrypt_stream",
    "encrypted_size",
    "file_downloads",
    "file_records",
    "hold_file",
    "is_sha256",
    "is_valid_key",
    "key_provider",
    "object_context",
    "object_store",
    "organization_keys",
    "page_key_shredded",
    "plaintext_size",
    "replica_store",
]


class PrivateStorageSettings(Protocol):
    """What `object_store` reads: `ApiSettings`, `WorkerSettings`, `PublisherSettings`."""

    @property
    def s3_endpoint(self) -> object: ...
    @property
    def kimoko_storage_bucket_working(self) -> str: ...
    @property
    def kimoko_storage_bucket_archive(self) -> str: ...
    @property
    def kimoko_storage_bucket_derivatives(self) -> str: ...
    @property
    def s3_private_access_key_file(self) -> SecretStr: ...
    @property
    def s3_private_secret_key_file(self) -> SecretStr: ...


class KeySettings(Protocol):
    """What `key_provider` reads: `ApiSettings`, `WorkerSettings`, `PublisherSettings`."""

    @property
    def key_provider(self) -> Literal["openbao", "local"]: ...
    @property
    def openbao_addr(self) -> object | None: ...
    @property
    def openbao_token_file(self) -> SecretStr | None: ...
    @property
    def local_master_key_file(self) -> SecretStr | None: ...


def object_store(settings: PrivateStorageSettings) -> S3ObjectStore:
    """The private store with the service account of the process (`svc-private`).

    Settings without `s3_presign_endpoint` (`worker-publisher`, which hands no link out) sign
    against the internal endpoint."""
    presign = getattr(settings, "s3_presign_endpoint", None) or settings.s3_endpoint
    return S3ObjectStore(
        endpoint=str(settings.s3_endpoint).rstrip("/"),
        presign_endpoint=str(presign).rstrip("/"),
        buckets={
            Bucket.WORKING: settings.kimoko_storage_bucket_working,
            Bucket.ARCHIVE: settings.kimoko_storage_bucket_archive,
            Bucket.DERIVATIVES: settings.kimoko_storage_bucket_derivatives,
        },
        access_key=settings.s3_private_access_key_file.get_secret_value().strip(),
        secret_key=settings.s3_private_secret_key_file.get_secret_value().strip(),
    )


def archive_sweeper(settings: WorkerSettings) -> S3ArchiveSweeper:
    """The archive seen by `svc-orphan-sweeper`, for `storage.orphan_sweep` alone."""
    settings.require("s3_orphan_sweeper_access_key_file", "s3_orphan_sweeper_secret_key_file")
    assert settings.s3_orphan_sweeper_access_key_file is not None
    assert settings.s3_orphan_sweeper_secret_key_file is not None
    return S3ArchiveSweeper(
        endpoint=str(settings.s3_endpoint).rstrip("/"),
        bucket=settings.kimoko_storage_bucket_archive,
        access_key=settings.s3_orphan_sweeper_access_key_file.get_secret_value().strip(),
        secret_key=settings.s3_orphan_sweeper_secret_key_file.get_secret_value().strip(),
    )


def replica_store(settings: WorkerSettings) -> S3ObjectStore | None:
    """The replica of the archive seen by `svc-fixity-reader` (read only, ADR 0092); `None` when
    no replica is configured (`KIMOKO_STORAGE_BUCKET_ARCHIVE_REPLICA` empty). Same object keys as
    the primary: replication keeps them."""
    bucket = settings.kimoko_storage_bucket_archive_replica
    if bucket is None:
        return None
    settings.require("s3_fixity_reader_access_key_file", "s3_fixity_reader_secret_key_file")
    assert settings.s3_fixity_reader_access_key_file is not None
    assert settings.s3_fixity_reader_secret_key_file is not None
    endpoint = str(settings.s3_replica_endpoint or settings.s3_endpoint).rstrip("/")
    return S3ObjectStore(
        endpoint=endpoint,
        presign_endpoint=endpoint,  # never signs: nothing of the replica is handed out
        buckets={Bucket.ARCHIVE: bucket},
        access_key=settings.s3_fixity_reader_access_key_file.get_secret_value().strip(),
        secret_key=settings.s3_fixity_reader_secret_key_file.get_secret_value().strip(),
    )


def file_downloads(state: object) -> FileDownloads:
    """The download service from the state of an application (`build_app`); `503` if unwired."""
    store: ObjectStore | None = getattr(state, "object_store", None)
    provider: KeyProvider | None = getattr(state, "key_provider", None)
    if store is None or provider is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return FileDownloads(store, OrganizationKeys(provider))


def organization_keys(state: object) -> OrganizationKeys:
    """The organisation keys from the state of an application; `503` if unwired."""
    provider: KeyProvider | None = getattr(state, "key_provider", None)
    if provider is None:
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return OrganizationKeys(provider)


def key_provider(settings: KeySettings) -> KeyProvider:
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
