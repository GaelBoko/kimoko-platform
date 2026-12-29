"""Verification of the seal of a page, asked for and run later (E5.8, API-08; INV-1, INV-6,
ADR 0039).

`request_verification` records the demand in the outbox; the handler runs `SealVerification.verify`
on the queue `fixity`. Every file of the page (manifest, PDF/A, files of the blocks) is decrypted
with the key of the page and hashed again, then what the database says of the page is compared with
the manifest: a difference is recorded against the manifest file, since `fixity_check` is about
files. Each file gets one check and one journal entry.

Anyone who reads a page may ask, and a page weighs up to 50 MiB: a demand older than a conclusive
verification of the page runs nothing.

E13.2a (ADR 0092): a verification reads one copy, `primary` by default. On another copy (the
replica) the files are hashed again but the database is not compared with the manifest: that
comparison says nothing about the copy and is made on the primary. `sweep` is the daily check of
`ArchiveFixitySweep`: it always runs, whatever was found before.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.archiving.domain.verification import (
    BlockDigest,
    Integrity,
    SealedDigests,
    integrity_of,
    parse_manifest,
)
from kimoko.modules.archiving.events import SealVerificationRequested
from kimoko.modules.archiving.repositories import seal
from kimoko.modules.archiving.services.fingerprints import text_content_sha256
from kimoko.modules.documents.api import (
    SealedContent,
    read_sealed_content,
    require_archived_page,
)
from kimoko.modules.storage.api import (
    PRIMARY,
    FixityOutcome,
    FixityService,
    KeyProvider,
    KeyProviderError,
    ObjectStore,
    OrganizationKeys,
    file_records,
)

__all__ = [
    "ExaminedFile",
    "ExaminedPage",
    "SealReading",
    "SealVerification",
    "VerificationRequest",
    "request_verification",
]

EXAMINED_FILE_MAX_BYTES = 50 * 1024 * 1024  # as `archive_max_page_bytes`: a page weighs no more

_log = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class VerificationRequest:
    page_id: UUID
    requested_at: datetime


@dataclass(frozen=True, slots=True)
class SealReading:
    page_id: UUID
    sealed_hash: str
    manifest_version: int
    manifest: dict[str, Any] | None  # `None` when the stored object is not the sealed one
    integrity: Integrity


async def request_verification(
    sessions: async_sessionmaker[AsyncSession],
    policy: AccessPolicy,
    page_id: UUID,
    *,
    on_commit: CommitHook[VerificationRequest] | None = None,
) -> VerificationRequest:
    async with UnitOfWork(sessions, policy.context.db_scope()) as uow:
        await require_archived_page(uow, policy, page_id)
        asked = VerificationRequest(page_id, clock.now())
        await Outbox().add(
            uow, AuditActor.of(policy.context), SealVerificationRequested(page_id=page_id)
        )
        if on_commit is not None:
            await on_commit(uow, asked)
    return asked


@dataclass(frozen=True, slots=True)
class ExaminedFile[R]:
    """A file of a page, hashed again; `inspection` is what the caller read in its clear bytes
    (`None` if it was not intact, too large, or the reading failed)."""

    file_id: UUID
    media_type: str
    role: str  # `file_object.role`: `archival_rendition` or `block_file`
    outcome: str  # `ok`, `mismatch`, `missing`, `unreadable`, `error`
    inspection: R | None


@dataclass(frozen=True, slots=True)
class ExaminedPage[R]:
    page_id: UUID
    sealed: bool  # the manifest is intact and says what the database holds
    files: tuple[ExaminedFile[R], ...]  # every file of the page except its manifest


class SealVerification:
    def __init__(
        self, store: ObjectStore, provider: KeyProvider, *, copy_location: str = PRIMARY
    ) -> None:
        self._provider = provider
        self._fixity = FixityService(store, OrganizationKeys(provider), copy_location=copy_location)

    @property
    def copy_location(self) -> str:
        return self._fixity.copy_location

    async def read(
        self,
        sessions: async_sessionmaker[AsyncSession],
        policy: AccessPolicy,
        page_id: UUID,
    ) -> SealReading:
        """The manifest and the latest result, for someone who reads the page. Writes nothing."""
        organization_id = policy.context.organization_id
        if organization_id is None:
            raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
        async with UnitOfWork(sessions, policy.context.db_scope()) as uow:
            await require_archived_page(uow, policy, page_id)
            record, content = await self._sealed(uow, organization_id, page_id)
            manifest = await self._fixity.examine(
                uow,
                organization_id,
                record.manifest_file_id,
                data_key=lambda: self._page_key(uow, organization_id, page_id),
                expected_sha256=record.manifest_sha256,
                keep_content=True,
            )
            integrity = await self._integrity(uow, organization_id, _files(record, content))
        return SealReading(
            page_id,
            record.manifest_sha256,
            record.manifest_version,
            None if manifest.content is None else json.loads(manifest.content),
            integrity,
        )

    async def verify(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        page_id: UUID,
        *,
        requested_at: datetime,
    ) -> None:
        await seal.lock_verification(uow.session, page_id)  # two demands: one computation
        content = await read_sealed_content(uow, organization_id, page_id)
        if content is None:  # withdrawn since the demand: nothing is sealed to compare with
            _log.info("seal_verification_skipped", page_id=str(page_id))
            return
        record, content = await self._sealed(uow, organization_id, page_id)
        files = _files(record, content)
        known = await self._integrity(uow, organization_id, files)
        if (
            known.outcome in ("ok", "failed")
            and known.checked_at is not None
            and known.checked_at >= requested_at
        ):
            return

        await self._check(uow, actor, organization_id, page_id, record, content)

    async def sweep(
        self, uow: UnitOfWork, actor: AuditActor, organization_id: UUID, page_id: UUID
    ) -> bool | None:
        """Hash every file of the page again on this copy and record each result (E13.2a).
        `None` if the page has no seal to compare with any more (withdrawn), else whether every
        file is intact."""
        await seal.lock_verification(uow.session, page_id)
        if await read_sealed_content(uow, organization_id, page_id) is None:
            return None
        record, content = await self._sealed(uow, organization_id, page_id)
        return await self._check(uow, actor, organization_id, page_id, record, content)

    async def last_checked(
        self, uow: UnitOfWork, organization_id: UUID, page_ids: list[UUID]
    ) -> dict[UUID, datetime | None]:
        """When each sealed page was last swept on this copy, by its manifest (always checked
        with the other files); `None` if never."""
        manifests = await seal.manifest_files(uow.session, organization_id, page_ids)
        checked = await self._fixity.last_checked(uow, organization_id, list(manifests.values()))
        return {page: checked.get(manifest) for page, manifest in manifests.items()}

    async def _check(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        page_id: UUID,
        record: seal.SealRecord,
        content: SealedContent,
    ) -> bool:
        manifest, others = await self._examine_all(uow, organization_id, page_id, record, content)
        results = (manifest, *(outcome for outcome, _ in others))
        for result in results:  # every file read before the journal is locked
            await self._fixity.record(uow, actor, organization_id, result)
        return all(result.ok for result in results)

    async def examine[R](
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        inspect: Callable[[bytes], R],
    ) -> ExaminedPage[R] | None:
        """Hash the files of an archived page again and let `inspect` read the clear bytes of the
        intact ones (E10.3c2). Records nothing: no check, no journal entry. `None` if the page has
        no seal to compare with (withdrawn)."""
        if await read_sealed_content(uow, organization_id, page_id) is None:
            return None
        record, content = await self._sealed(uow, organization_id, page_id)
        manifest, others = await self._examine_all(
            uow, organization_id, page_id, record, content, inspect
        )
        records = await file_records(uow, organization_id, [o.file_id for o, _ in others])
        return ExaminedPage(
            page_id,
            manifest.outcome == "ok",
            tuple(
                ExaminedFile(
                    o.file_id,
                    records[o.file_id].media_type,
                    records[o.file_id].role.value,
                    o.outcome,
                    found,
                )
                for o, found in others
            ),
        )

    async def _examine_all[R](
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_id: UUID,
        record: seal.SealRecord,
        content: SealedContent,
        inspect: Callable[[bytes], R] | None = None,
    ) -> tuple[FixityOutcome, list[tuple[FixityOutcome, R | None]]]:
        files = _files(record, content)

        async def page_key() -> bytes:
            return await self._page_key(uow, organization_id, page_id)

        manifest = await self._fixity.examine(
            uow,
            organization_id,
            record.manifest_file_id,
            data_key=page_key,
            expected_sha256=record.manifest_sha256,
            keep_content=True,
        )
        sizes = await file_records(uow, organization_id, files[1:])
        others: list[tuple[FixityOutcome, R | None]] = []
        for file_id in files[1:]:
            keep = inspect is not None and sizes[file_id].size_bytes <= EXAMINED_FILE_MAX_BYTES
            result = await self._fixity.examine(
                uow, organization_id, file_id, data_key=page_key, keep_content=keep
            )
            found: R | None = None
            if inspect is not None and result.content is not None:
                try:
                    found = inspect(result.content)
                except Exception:  # the file stays uninspected; the rule says so
                    _log.warning("file_inspection_failed", file_id=str(file_id))
            others.append((replace(result, content=None), found))
        # Intact: it can be the reference. The database is compared on the primary only.
        if manifest.content is not None and self.copy_location == PRIMARY:
            held = await self._held_digests(uow, organization_id, content)
            if (
                content.sealed_hash != record.manifest_sha256
                or parse_manifest(manifest.content) != held
            ):
                manifest = replace(manifest, outcome="mismatch")
        return replace(manifest, content=None), others

    async def _sealed(
        self, uow: UnitOfWork, organization_id: UUID, page_id: UUID
    ) -> tuple[seal.SealRecord, SealedContent]:
        record = await seal.read_page_seal(uow.session, organization_id, page_id)
        content = await read_sealed_content(uow, organization_id, page_id)
        if record is None or content is None:  # an archived page always has its seal
            raise KimokoError(ErrorCode.INTERNAL_ERROR)
        return record, content

    async def _page_key(self, uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> bytes:
        stored = await seal.read_page_key(uow.session, organization_id, page_id)
        if stored is None:
            raise KeyProviderError("the page has no key")
        kek_ref, wrapped = stored
        return await self._provider.unwrap(organization_id, wrapped, kek_ref)

    async def _integrity(
        self, uow: UnitOfWork, organization_id: UUID, files: Sequence[UUID]
    ) -> Integrity:
        return integrity_of(
            [await self._fixity.last(uow, organization_id, file_id) for file_id in files]
        )

    async def _held_digests(
        self, uow: UnitOfWork, organization_id: UUID, content: SealedContent
    ) -> SealedDigests:
        """The page as the database holds it today."""
        ids = [content.archival_file_id, *(b.file_id for b in content.blocks if b.file_id)]
        records = await file_records(uow, organization_id, ids)
        return SealedDigests(
            records[content.archival_file_id].sha256,
            tuple(
                BlockDigest(
                    position=b.position,
                    type=b.type,
                    content_sha256=text_content_sha256(b.text_plain, b.text_content)
                    if b.type == "text"
                    else None,
                    file_sha256=None if b.file_id is None else records[b.file_id].sha256,
                )
                for b in content.blocks
            ),
        )


def _files(record: seal.SealRecord, content: SealedContent) -> list[UUID]:
    """The files of the page, the manifest first; a file used twice is listed once."""
    found = [record.manifest_file_id, content.archival_file_id]
    found += [b.file_id for b in content.blocks if b.file_id is not None]
    return list(dict.fromkeys(found))
