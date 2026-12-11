"""Targeted integrity check of one stored object (E3.6; SECURITY_MODEL §9.4, DB-06).

Reads the object, decrypts it (organisation DEK) and compares the SHA-256 of the **clear** content
with the one recorded at write time (§9.4: the hash is the clear one). The result is one
append-only `fixity_check` row and one journal entry in the same transaction; a missing, unreadable
or altered object also emits `FixityFailed`. An `error` (store or key service unreachable) is
recorded but is neither a success nor an alarm about the object.

Only the `primary` copy exists in E3; replicas arrive with E13.2. Archive objects (`page_dek`,
E5) are not readable here yet.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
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

__all__ = ["FixityOutcome", "FixityService", "UnsupportedEncryptionError"]

_log = structlog.get_logger(__name__)
PRIMARY = "primary"
_FAILURES = frozenset({"mismatch", "missing", "unreadable"})


class UnsupportedEncryptionError(Exception):
    """The object's encryption is not readable by this service yet (`page_dek`, E5)."""


@dataclass(frozen=True, slots=True)
class FixityOutcome:
    file_id: UUID
    outcome: str
    observed_sha256: str | None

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
        file = await self._files.get(uow, organization_id, file_id)
        if file.purged_at is not None:  # removed on purpose, not an integrity failure
            raise KimokoError(ErrorCode.NOT_FOUND)
        if file.encryption == "page_dek":
            raise UnsupportedEncryptionError(file.encryption)
        outcome, observed = await self._read(uow, organization_id, file)
        await fixity.insert(
            uow.session,
            organization_id,
            file.id,
            copy_location=PRIMARY,
            outcome=outcome,
            observed_sha256=observed,
        )
        failed = outcome != "ok"
        await self._audit.append(
            uow,
            actor,
            AuditOperation.FIXITY_FAILED if failed else AuditOperation.FIXITY_CHECKED,
            "file_object",
            file.id,
            {"outcome": outcome, "copy_location": PRIMARY},
        )
        if outcome in _FAILURES:
            await self._outbox.add(
                uow, actor, FixityFailed(file_object_id=file.id, copy_location=PRIMARY)
            )
            _log.error("fixity_failed", file_id=str(file.id), outcome=outcome)
        return FixityOutcome(file.id, outcome, observed)

    async def _read(
        self, uow: UnitOfWork, organization_id: UUID, file: FileRecord
    ) -> tuple[str, str | None]:
        try:
            if await self._store.head(file.bucket, file.object_key) is None:
                return "missing", None
            chunks = self._store.get_stream(file.bucket, file.object_key)
            if file.encryption == "org_dek":
                dek = await self._keys.dek(uow, organization_id, create=False)
                chunks = decrypt_stream(
                    dek, chunks, context=object_context(file.bucket, file.object_key)
                )
            digest = hashlib.sha256()
            async for chunk in chunks:
                digest.update(chunk)
        except ObjectNotFoundError:
            return "missing", None
        except EnvelopeError:
            return "unreadable", None  # the container no longer authenticates: altered or cut
        except Exception:
            _log.warning("fixity_error", file_id=str(file.id))
            return "error", None
        observed = digest.hexdigest()
        return ("ok" if observed == file.sha256 else "mismatch"), observed
