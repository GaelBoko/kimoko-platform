"""Targeted integrity check of one stored object (E3.6; SECURITY_MODEL §9.4, DB-06).

Reads the object, decrypts it (organisation DEK) and compares the SHA-256 of the **clear** content
with the one recorded at write time (§9.4: the hash is the clear one). The result is one
append-only `fixity_check` row and one journal entry in the same transaction; a missing, unreadable
or altered object also emits `FixityFailed`. An `error` (store or key service unreachable) is
recorded but is neither a success nor an alarm about the object.

Only the `primary` copy exists in E3; replicas arrive with E13.2. An archive object (`page_dek`) is
readable only with the key of its page, which the caller provides (E5.8).

`examine` reads and writes nothing, `record` writes: a caller checking several files reads them all
first, so that the lock of the journal chain is not held while objects are being read.
"""

from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

import structlog

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.events import Outbox
from kimoko.modules.storage.domain.envelope import EnvelopeError, decrypt_stream
from kimoko.modules.storage.domain.keys import object_context
from kimoko.modules.storage.domain.object_store import ObjectNotFoundError, ObjectStore
from kimoko.modules.storage.events import FixityFailed
from kimoko.modules.storage.repositories import fixity
from kimoko.modules.storage.repositories.files import FileRecord
from kimoko.modules.storage.services.files import FileService
from kimoko.modules.storage.services.organization_keys import OrganizationKeys

__all__ = ["DataKeySource", "FixityOutcome", "FixityService", "UnsupportedEncryptionError"]

# Called inside the read: a key service that fails gives `error`, not a crash.
type DataKeySource = Callable[[], Awaitable[bytes]]

_log = structlog.get_logger(__name__)
PRIMARY = "primary"
_FAILURES = frozenset({"mismatch", "missing", "unreadable"})


class UnsupportedEncryptionError(Exception):
    """A `page_dek` object cannot be read without the key of its page."""


@dataclass(frozen=True, slots=True)
class FixityOutcome:
    file_id: UUID
    outcome: str
    observed_sha256: str | None
    content: bytes | None = field(default=None, repr=False, compare=False)  # only if asked

    @property
    def ok(self) -> bool:
        return self.outcome == "ok"


class FixityService:
    def __init__(self, store: ObjectStore, keys: OrganizationKeys) -> None:
        self._store = store
        self._keys = keys
        self._files = FileService(store)
        self._audit = AuditLog()
        self._outbox = Outbox()

    async def check(
        self, uow: UnitOfWork, actor: AuditActor, organization_id: UUID, file_id: UUID
    ) -> FixityOutcome:
        result = await self.examine(uow, organization_id, file_id)
        await self.record(uow, actor, organization_id, result)
        return result

    async def examine(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        file_id: UUID,
        *,
        data_key: DataKeySource | None = None,
        expected_sha256: str | None = None,
        keep_content: bool = False,
    ) -> FixityOutcome:
        """Read the object and compare it with `expected_sha256`, by default the hash recorded
        for the file. `keep_content` returns the clear bytes of an intact object (small files)."""
        file = await self._files.get(uow, organization_id, file_id)
        if file.purged_at is not None:  # removed on purpose, not an integrity failure
            raise KimokoError(ErrorCode.NOT_FOUND)
        if file.encryption == "page_dek" and data_key is None:
            raise UnsupportedEncryptionError(file.encryption)
        outcome, observed, content = await self._read(
            uow, organization_id, file, data_key, expected_sha256 or file.sha256, keep_content
        )
        return FixityOutcome(file.id, outcome, observed, content)

    async def record(
        self, uow: UnitOfWork, actor: AuditActor, organization_id: UUID, result: FixityOutcome
    ) -> None:
        await fixity.insert(
            uow.session,
            organization_id,
            result.file_id,
            copy_location=PRIMARY,
            outcome=result.outcome,
            observed_sha256=result.observed_sha256,
        )
        await self._audit.append(
            uow,
            actor,
            AuditOperation.FIXITY_CHECKED if result.ok else AuditOperation.FIXITY_FAILED,
            "file_object",
            result.file_id,
            {"outcome": result.outcome, "copy_location": PRIMARY},
        )
        if result.outcome in _FAILURES:
            await self._outbox.add(
                uow, actor, FixityFailed(file_object_id=result.file_id, copy_location=PRIMARY)
            )
            _log.error("fixity_failed", file_id=str(result.file_id), outcome=result.outcome)

    async def last(
        self, uow: UnitOfWork, organization_id: UUID, file_id: UUID
    ) -> tuple[str, datetime] | None:
        """(outcome, instant) of the latest check of the file, `None` if never checked."""
        found = await fixity.last_for(uow.session, organization_id, file_id)
        return None if found is None else (found.outcome, found.checked_at)

    async def _read(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        file: FileRecord,
        data_key: DataKeySource | None,
        expected: str,
        keep_content: bool,
    ) -> tuple[str, str | None, bytes | None]:
        kept = bytearray()
        try:
            if await self._store.head(file.bucket, file.object_key) is None:
                return "missing", None, None
            chunks = self._store.get_stream(file.bucket, file.object_key)
            if file.encryption != "none":
                if file.encryption == "page_dek":
                    assert data_key is not None  # `examine` refused otherwise
                    key = await data_key()
                else:
                    key = await self._keys.dek(uow, organization_id, create=False)
                chunks = decrypt_stream(
                    key, chunks, context=object_context(file.bucket, file.object_key)
                )
            digest = hashlib.sha256()
            async for chunk in chunks:
                digest.update(chunk)
                if keep_content:
                    kept.extend(chunk)
        except ObjectNotFoundError:
            return "missing", None, None
        except EnvelopeError:
            return "unreadable", None, None  # the container no longer authenticates
        except Exception:
            _log.warning("fixity_error", file_id=str(file.id))
            return "error", None, None
        observed = digest.hexdigest()
        if observed != expected:
            return "mismatch", observed, None
        return "ok", observed, bytes(kept) if keep_content else None
