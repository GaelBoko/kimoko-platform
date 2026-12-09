"""Download links for private files (E3.5; SEC-10, `FILE_ACCESSED`).

`issue` is called by the module that owns the resource **after** its own rights check
(`document.read`, `file.original.read`, the creator of an upload...): it only hands out a link for
a file that exists and is `clean`, and journals the access to an original in the same transaction.
`open` redeems the link: signature, expiry, file still `clean`, then the decrypted stream.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import NotFoundError
from kimoko.modules.storage.domain.download import (
    DOWNLOAD_TTL,
    ORIGINAL_ROLES,
    DownloadClaims,
    InvalidDownloadLinkError,
    inline_allowed,
    sign,
    unverified_claims,
    verified_claims,
)
from kimoko.modules.storage.domain.envelope import decrypt_stream
from kimoko.modules.storage.domain.keys import ScanState, object_context
from kimoko.modules.storage.domain.object_store import ObjectStore
from kimoko.modules.storage.repositories.files import FileRecord
from kimoko.modules.storage.services.files import FileService
from kimoko.modules.storage.services.organization_keys import OrganizationKeys

__all__ = ["DownloadLink", "FileDownloads", "OpenedFile"]


@dataclass(frozen=True, slots=True)
class DownloadLink:
    token: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class OpenedFile:
    file: FileRecord
    inline: bool
    filename: str
    _dek: bytes
    _store: ObjectStore

    def stream(self) -> AsyncIterator[bytes]:
        return decrypt_stream(
            self._dek,
            self._store.get_stream(self.file.bucket, self.file.object_key),
            context=object_context(self.file.bucket, self.file.object_key),
        )


class FileDownloads:
    def __init__(self, store: ObjectStore, keys: OrganizationKeys) -> None:
        self._store = store
        self._keys = keys
        self._files = FileService(store)
        self._audit = AuditLog()

    async def issue(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        file_id: UUID,
        *,
        filename: str,
        ttl: timedelta = DOWNLOAD_TTL,
    ) -> DownloadLink:
        file = await self._files.get(uow, organization_id, file_id)
        if file.scan_state is not ScanState.CLEAN:
            raise NotFoundError()  # not readable before the antivirus says so (INV-11)
        dek = await self._keys.dek(uow, organization_id)
        expires_at = clock.now() + ttl
        claims = DownloadClaims(
            organization_id, file.id, expires_at, inline_allowed(file.media_type), filename[:255]
        )
        if file.role in ORIGINAL_ROLES:  # SECURITY_MODEL §11: reading an original is journaled
            await self._audit.append(
                uow,
                actor,
                AuditOperation.FILE_ACCESSED,
                "file_object",
                file.id,
                {"role": file.role.value},
            )
        return DownloadLink(sign(dek, claims), expires_at)

    @staticmethod
    def organization_of(token: str) -> UUID:
        """The organisation named by a link (unverified): to open its transaction."""
        try:
            return unverified_claims(token).organization_id
        except InvalidDownloadLinkError:
            raise NotFoundError() from None

    async def open(self, uow: UnitOfWork, token: str) -> OpenedFile:
        try:
            organization_id = unverified_claims(token).organization_id
            dek = await self._keys.dek(uow, organization_id, create=False)
            claims = verified_claims(dek, token, clock.now())
        except (InvalidDownloadLinkError, LookupError):
            raise NotFoundError() from None
        file = await self._files.get(uow, claims.organization_id, claims.file_id)
        if file.scan_state is not ScanState.CLEAN:
            raise NotFoundError()
        return OpenedFile(file, claims.inline, claims.filename, dek, self._store)
