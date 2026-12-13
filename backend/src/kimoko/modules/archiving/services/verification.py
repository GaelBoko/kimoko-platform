"""Verification of the seal of a page, asked for and run later (E5.8, API-08; INV-1, INV-6,
ADR 0039).

`request_verification` records the demand in the outbox; the handler runs `SealVerification.verify`
on the queue `fixity`. Every file of the page (manifest, PDF/A, files of the blocks) is decrypted
with the key of the page and hashed again, then what the database says of the page is compared with
the manifest: a difference is recorded against the manifest file, since `fixity_check` is about
files. Each file gets one check and one journal entry.

Anyone who reads a page may ask, and a page weighs up to 50 MiB: a demand older than a conclusive
verification of the page runs nothing.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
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
    FixityService,
    KeyProvider,
    KeyProviderError,
    ObjectStore,
    OrganizationKeys,
    file_records,
)

__all__ = ["SealReading", "SealVerification", "VerificationRequest", "request_verification"]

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


class SealVerification:
    def __init__(self, store: ObjectStore, provider: KeyProvider) -> None:
        self._provider = provider
        self._fixity = FixityService(store, OrganizationKeys(provider))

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
        others = [
            await self._fixity.examine(uow, organization_id, file_id, data_key=page_key)
            for file_id in files[1:]
        ]
        if manifest.content is not None:  # intact: it can be the reference
            held = await self._held_digests(uow, organization_id, content)
            if (
                content.sealed_hash != record.manifest_sha256
                or parse_manifest(manifest.content) != held
            ):
                manifest = replace(manifest, outcome="mismatch")
        for result in (manifest, *others):  # all read before the journal is locked
            await self._fixity.record(uow, actor, organization_id, result)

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
