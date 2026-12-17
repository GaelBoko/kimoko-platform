"""Core of the seal of a page (dossier-technique §6.6 and the `archive` service steps 3 to 7;
E5.4b; INV-1, INV-2, INV-6, R5, ADR 0028, 0031, 0033).

Runs in the transaction of the caller, which holds the draft it read with the rights of the page
(`read_draft_snapshot`), checks the token and the state of the document and commits (E5.4c). In
order, under the lock of the document:

1. the number the page takes, and a data key of its own (DEK of the page);
2. each file of the page, then the PDF/A of the preview, is decrypted with the organisation key and
   written again under the page key in `archive`, under a content-addressed key. An object that no
   `file_object` row references is a leftover of an earlier attempt that rolled back, and is
   replaced (ADR 0031); a referenced one is never touched. The copies in `working` stay;
3. the manifest is built, canonical, written the same way; its SHA-256 is `page.sealed_hash`;
4. the blocks point at their archived file, the page becomes `archived` (documents side);
5. `PAGE_ARCHIVED` is journalled (`PAGE_ERRATUM_ADDED` too for an erratum), then the key and the
   seal are inserted: the seal names the journal entry.

Writes to the object store precede the COMMIT; if the transaction fails, they are orphans.
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.archiving.domain.manifest import (
    MANIFEST_VERSION,
    ManifestBlock,
    ManifestConsent,
    ManifestFile,
    ManifestInput,
    ManifestPage,
    ManifestSource,
)
from kimoko.modules.archiving.repositories import seal
from kimoko.modules.archiving.services.fingerprints import seal_manifest, text_content_sha256
from kimoko.modules.documents.api import (
    ConsentView,
    DraftSnapshot,
    mark_page_archived,
    reserve_page_number,
)
from kimoko.modules.identity.api import signatory
from kimoko.modules.storage.api import (
    Bucket,
    FileRecord,
    FileRole,
    FileService,
    KeyProvider,
    ObjectExistsError,
    ObjectStore,
    OrganizationKeys,
    ScanState,
    content_key,
    decrypt_stream,
    encrypt_stream,
    encrypted_size,
    file_records,
    object_context,
)

__all__ = ["PageSealer", "SealedPage"]

PDFA_FLAVOUR = "3b"


@dataclass(frozen=True, slots=True)
class SealedPage:
    page_id: UUID
    number: int
    sealed_hash: str
    sealed_at: datetime
    manifest_file_id: UUID
    archival_file_id: UUID
    audit_entry_id: UUID
    document_state: str  # of the document, after the page (R8)


class _Counter:
    size = 0


@dataclass(frozen=True, slots=True)
class _Copy:
    record: FileRecord
    size_bytes: int  # of the clear content


class PageSealer:
    def __init__(
        self,
        *,
        store: ObjectStore,
        provider: KeyProvider,
        software_version: str,
        renderer: str,
        audit: AuditLog | None = None,
    ) -> None:
        self._store = store
        self._provider = provider
        self._keys = OrganizationKeys(provider)
        self._files = FileService(store)
        self._software_version = software_version
        self._renderer = renderer
        self._audit = audit or AuditLog()

    async def seal(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        snapshot: DraftSnapshot,
        preview: FileRecord,
        *,
        sealed_by: UUID,
    ) -> SealedPage:
        """Archive `snapshot`, whose PDF/A is the stored file `preview` (verified, validated)."""
        page, document = snapshot.page, snapshot.document
        organization_id = document.organization_id
        number = await reserve_page_number(uow, organization_id, document.id)  # locks
        page_key = await self._provider.generate_data_key(organization_id)
        org_key = await self._keys.dek(uow, organization_id)
        scope = (document.id, page.id)

        async def copy(source: FileRecord, role: FileRole) -> _Copy:
            return await self._copy(
                uow, organization_id, org_key, page_key.plaintext, source, role, scope, sealed_by
            )

        copies: dict[UUID, _Copy] = {}  # by source file: a file used twice is copied once
        block_files: dict[UUID, UUID] = {}
        for view in snapshot.blocks:
            source_id = view.record.file_id
            if source_id is None:
                continue
            if source_id not in copies:
                copies[source_id] = await copy(snapshot.files[source_id], FileRole.BLOCK_FILE)
            block_files[view.record.id] = copies[source_id].record.id
        rendition = await copy(preview, FileRole.ARCHIVAL_RENDITION)

        sealed_at = clock.now()
        who = await signatory(uow, organization_id, sealed_by)
        proofs = await file_records(uow, organization_id, _proof_ids(snapshot))
        manifest = seal_manifest(
            ManifestInput(
                organization_id=organization_id,
                organization_slug=who.organization_slug,
                document_id=document.id,
                document_slug=document.slug,
                document_title=document.title,
                page=ManifestPage(
                    id=page.id,
                    number=number,
                    title=page.title,
                    date_start=page.page_date_start,
                    date_end=page.page_date_end,
                    date_precision=page.date_precision,
                    author_label=page.author_label,
                    section_label=page.section_label,
                    corrects_page_number=snapshot.corrects_page_number,
                    unsourced_accepted=page.unsourced_accepted,
                ),
                blocks=_manifest_blocks(snapshot),
                rendition=ManifestFile(
                    rendition.record.sha256, "application/pdf", rendition.size_bytes
                ),
                pdfa_flavour=PDFA_FLAVOUR,
                verapdf_outcome="passed",  # the preview exists only if the validator passed
                consents=_manifest_consents(snapshot, proofs),
                sealed_at=sealed_at,
                sealed_by_id=sealed_by,
                sealed_by_name=who.display_name,
                sealed_by_orcid=who.orcid,
                software_version=self._software_version,
                renderer=self._renderer,
            )
        )
        manifest_file = await self._write(
            uow,
            organization_id,
            page_key.plaintext,
            lambda: _bytes(manifest.content),
            manifest.sha256,
            lambda: len(manifest.content),
            role=FileRole.MANIFEST,
            media_type="application/json",
            extension="json",
            scope=scope,
            created_by=sealed_by,
        )

        document_state = await mark_page_archived(
            uow,
            organization_id,
            document.id,
            page.id,
            number=number,
            archived_by=sealed_by,
            archived_at=sealed_at,
            sealed_hash=manifest.sha256,
            archival_file_id=rendition.record.id,
            block_files=block_files,
        )
        entry = await self._audit.append(
            uow,
            actor,
            AuditOperation.PAGE_ARCHIVED,
            "page",
            page.id,
            {
                "document_id": str(document.id),
                "number": number,
                "sealed_hash": manifest.sha256,
                "block_count": len(snapshot.blocks),
            },
        )
        if page.corrects_page_id is not None:  # ADR 0031, point 5
            await self._audit.append(
                uow,
                actor,
                AuditOperation.PAGE_ERRATUM_ADDED,
                "page",
                page.id,
                {"corrects_page_id": str(page.corrects_page_id)},
            )
        await seal.insert_page_key(
            uow.session,
            organization_id,
            page.id,
            kek_ref=page_key.kek_ref,
            wrapped_dek=page_key.wrapped,
        )
        await seal.insert_page_seal(
            uow.session,
            organization_id,
            page.id,
            manifest_file_id=manifest_file.record.id,
            manifest_sha256=manifest.sha256,
            manifest_version=MANIFEST_VERSION,
            sealed_at=sealed_at,
            sealed_by=sealed_by,
            audit_entry_id=entry.id,
        )
        return SealedPage(
            page.id,
            number,
            manifest.sha256,
            sealed_at,
            manifest_file.record.id,
            rendition.record.id,
            entry.id,
            document_state,
        )

    # --- Copies ----------------------------------------------------------------------------

    async def _copy(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        org_key: bytes,
        page_key: bytes,
        source: FileRecord,
        role: FileRole,
        scope: tuple[UUID, UUID],
        created_by: UUID,
    ) -> _Copy:
        """Decrypt `source` (organisation key) and write it again under the page key."""
        counter = _Counter()

        def clear() -> AsyncIterator[bytes]:
            counter.size = 0  # a retried write starts again
            return self._clear(source, org_key, counter)

        return await self._write(
            uow,
            organization_id,
            page_key,
            clear,
            source.sha256,
            lambda: counter.size,
            role=role,
            media_type=source.media_type,
            extension=source.object_key.rsplit(".", 1)[-1],
            scope=scope,
            created_by=created_by,
        )

    async def _clear(
        self, source: FileRecord, org_key: bytes, counter: _Counter
    ) -> AsyncIterator[bytes]:
        digest = hashlib.sha256()
        async for chunk in decrypt_stream(
            org_key,
            self._store.get_stream(source.bucket, source.object_key),
            context=object_context(source.bucket, source.object_key),
        ):
            digest.update(chunk)
            counter.size += len(chunk)
            yield chunk
        if digest.hexdigest() != source.sha256:  # the store disagrees with the record (INV-1)
            raise KimokoError(ErrorCode.INTERNAL_ERROR)

    async def _write(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        page_key: bytes,
        chunks: Callable[[], AsyncIterator[bytes]],
        sha256: str,
        size: Callable[[], int],
        *,
        role: FileRole,
        media_type: str,
        extension: str,
        scope: tuple[UUID, UUID],
        created_by: UUID,
    ) -> _Copy:
        """Write `chunks()` under the page key at its content-addressed key in `archive`, and
        record it. A fresh iterator per attempt: a refused write may have consumed the first."""
        key = content_key(organization_id, *scope, role=role, sha256=sha256, extension=extension)
        context = object_context(Bucket.ARCHIVE, key)
        if await self._files.find(uow, organization_id, Bucket.ARCHIVE, key) is not None:
            raise KimokoError(ErrorCode.INTERNAL_ERROR)  # referenced: never written twice (INV-1)
        try:
            await self._store.put_stream(
                Bucket.ARCHIVE,
                key,
                encrypt_stream(page_key, chunks(), context=context),
                content_type=media_type,
            )
        except ObjectExistsError:  # unreferenced leftover of a rolled-back attempt (ADR 0031)
            await self._store.put_stream(
                Bucket.ARCHIVE,
                key,
                encrypt_stream(page_key, chunks(), context=context),
                content_type=media_type,
                overwrite=True,
            )
        written = size()
        record = await self._files.record(
            uow,
            organization_id,
            bucket=Bucket.ARCHIVE,
            key=key,
            role=role,
            media_type=media_type,
            size_bytes=encrypted_size(written),
            sha256=sha256,
            encryption="page_dek",
            created_by=created_by,
        )
        # Copied from a verified clean file, or produced here: nothing left to scan (ADR 0029).
        await self._files.set_scan_state(uow, organization_id, record.id, ScanState.CLEAN)
        return _Copy(record, written)


async def _bytes(value: bytes) -> AsyncIterator[bytes]:
    yield value


def _manifest_blocks(snapshot: DraftSnapshot) -> tuple[ManifestBlock, ...]:
    blocks: list[ManifestBlock] = []
    for view in snapshot.blocks:
        record = view.record
        blocks.append(
            ManifestBlock(
                position=record.position,
                type=record.type,
                language=record.language,
                sensitivity=record.sensitivity,
                caption=record.caption,
                content_sha256=text_content_sha256(record.text_plain, record.text_content)
                if record.type == "text"
                else None,
                file=None
                if view.file is None
                else ManifestFile(view.file.sha256, view.file.media_type, view.file.size_bytes),
                sources=tuple(
                    ManifestSource(
                        link.source.record.id,
                        link.source.record.source_type,
                        link.source.record.reference_text,
                        link.locator,
                    )
                    for link in view.sources
                ),
            )
        )
    return tuple(blocks)


def _consents(snapshot: DraftSnapshot) -> list[ConsentView]:
    return [*snapshot.page_consents, *(c for v in snapshot.blocks for c in v.consents)]


def _proof_ids(snapshot: DraftSnapshot) -> list[UUID]:
    return [c.record.proof_file_id for c in _consents(snapshot) if c.record.proof_file_id]


def _manifest_consents(
    snapshot: DraftSnapshot, proofs: dict[UUID, FileRecord]
) -> tuple[ManifestConsent, ...]:
    """The consents that apply today: a revoked or expired one was not relied on (R5)."""
    positions = {v.record.id: v.record.position for v in snapshot.blocks}
    return tuple(
        ManifestConsent(
            c.record.id,
            c.record.consent_type,
            c.record.scope,
            None if c.record.block_id is None else positions[c.record.block_id],
            None if c.record.proof_file_id is None else proofs[c.record.proof_file_id].sha256,
        )
        for c in _consents(snapshot)
        if c.valid
    )
