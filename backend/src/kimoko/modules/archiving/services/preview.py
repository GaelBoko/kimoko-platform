"""Archiving preview (API_SPECIFICATION.md §9.1; R5, INV-11, ADR 0029, 0031).

Writes nothing of the business state and journals nothing of its own: the preview changes no
state of the page (the only record is the encrypted PDF in `working` and its `file_object`, an
orphan until E5.7 if the person never confirms). The transaction that reads the draft is closed
before the render, which takes seconds; the draft is read once and the token binds its hash
(`draft_hash`), so archiving refuses a draft that changed since (`ARCHIVE_TOKEN_STALE`).

The PDF is produced only when the files are clean and the page has content: otherwise
`pdfa_valid` is `skipped`, which is never a success (INV-11). `archive_token` exists only when all
eight checks are `passed`.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import i18n
from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.action_tokens import (
    ActionClaims,
    ActionPurpose,
    ActionTokens,
    InvalidActionTokenError,
)
from kimoko.modules.archiving.domain.draft_hash import (
    DraftBlock,
    DraftConsent,
    DraftContent,
)
from kimoko.modules.archiving.domain.prechecks import (
    CheckOutcome,
    PrecheckBlock,
    PrecheckConsent,
    PrecheckFile,
    PrecheckPage,
    PrecheckResult,
    can_archive,
    run_prechecks,
)
from kimoko.modules.archiving.domain.rendition import (
    PdfaRenderer,
    PdfaValidator,
    RenditionBlock,
    RenditionError,
    RenditionFile,
    RenditionPage,
)
from kimoko.modules.archiving.events import PageArchived
from kimoko.modules.archiving.services.fingerprints import draft_hash
from kimoko.modules.archiving.services.labels import page_labels
from kimoko.modules.archiving.services.sealing import PageSealer, SealedPage
from kimoko.modules.documents.api import DraftSnapshot, read_draft_snapshot
from kimoko.modules.identity.api import signatory
from kimoko.modules.provenance.api import ConsentRecord
from kimoko.modules.storage.api import (
    Bucket,
    FileDownloads,
    FileRecord,
    FileRole,
    FileService,
    ObjectExistsError,
    ObjectStore,
    OrganizationKeys,
    ScanState,
    content_key,
    decrypt_stream,
    encrypt_stream,
    encrypted_size,
    object_context,
)

__all__ = ["ArchivePreview", "ArchivedPage", "PageArchiveService", "PreviewFile", "PreviewResult"]

TOKEN_TTL: Final = timedelta(minutes=15)
LINK_TTL: Final = timedelta(minutes=10)  # API_SPECIFICATION §9.1 (ADR 0033)
PDFA_CHECK: Final = "pdfa_valid"
_RETRY_AFTER_SECONDS: Final = 5
_USER_FAULTS: Final = frozenset({"image_too_large", "image_unreadable"})


@dataclass(frozen=True, slots=True)
class PreviewFile:
    download_token: str
    expires_at: datetime
    sha256: str
    page_count: int


@dataclass(frozen=True, slots=True)
class ArchivePreview:
    page_id: UUID
    next_number: int
    checks: tuple[PrecheckResult, ...]
    can_archive: bool
    preview: PreviewFile | None
    archive_token: str | None
    token_expires_at: datetime | None


@dataclass(frozen=True, slots=True)
class PreviewResult:
    preview: ArchivePreview
    locale: str  # of the messages


@dataclass(frozen=True, slots=True)
class ArchivedPage:
    sealed: SealedPage
    document_title: str
    signatory_id: UUID
    signatory_name: str
    signatory_orcid: str | None


@dataclass(frozen=True, slots=True)
class _Read:
    snapshot: DraftSnapshot
    prechecks: tuple[PrecheckResult, ...]
    draft_hash: str


@dataclass(frozen=True, slots=True)
class _Loaded:
    snapshot: DraftSnapshot
    prechecks: tuple[PrecheckResult, ...]
    draft_hash: str
    rendition: RenditionPage | None  # None: not rendered (checks not settled, ADR 0032)


def _skipped() -> PrecheckResult:
    return PrecheckResult(PDFA_CHECK, CheckOutcome.SKIPPED, "archiving.preview.pdfa_valid.skipped")


class PageArchiveService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        store: ObjectStore,
        keys: OrganizationKeys,
        downloads: FileDownloads,
        renderer: PdfaRenderer,
        validator: PdfaValidator,
        tokens: ActionTokens | None,
        sealer: PageSealer,
        max_page_bytes: int,
        timeout_seconds: float,
        outbox: Outbox | None = None,
    ) -> None:
        self._sessions = sessions
        self._store = store
        self._keys = keys
        self._downloads = downloads
        self._files = FileService(store)
        self._renderer = renderer
        self._validator = validator
        self._tokens = tokens  # None in a worker: it archives reviewed imports, with no token
        self._sealer = sealer
        self._outbox = outbox or Outbox()
        self._max_bytes = max_page_bytes
        self._timeout = timeout_seconds

    async def preview(self, policy: AccessPolicy, page_id: UUID, *, locale: str) -> PreviewResult:
        organization_id, user_id = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            loaded = await self._load(uow, policy, page_id)
        snapshot = loaded.snapshot
        checks = list(loaded.prechecks)
        pdf: bytes | None = None
        page_count = 0
        if loaded.rendition is None:
            checks.append(_skipped())
        else:
            check, pdf, page_count = await self._render(loaded.rendition, locale)
            checks.append(check)
        results = tuple(checks)
        ready = can_archive(results)
        shown: PreviewFile | None = None
        token: str | None = None
        expires: datetime | None = None
        if pdf is not None:
            sha256 = hashlib.sha256(pdf).hexdigest()
            async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
                file_id, link = await self._store_preview(
                    uow, policy, snapshot, pdf, sha256, user_id
                )
            shown = PreviewFile(link[0], link[1], sha256, page_count)
            if ready:
                assert self._tokens is not None  # an API process, which previews, holds them
                token, expires = self._tokens.issue(
                    ActionPurpose.ARCHIVE,
                    organization_id=organization_id,
                    user_id=user_id,
                    data={
                        "page_id": str(page_id),
                        "draft_hash": loaded.draft_hash,
                        "preview_sha256": sha256,
                        "preview_file_id": str(file_id),
                    },
                    ttl=TOKEN_TTL,
                )
        return PreviewResult(
            ArchivePreview(page_id, snapshot.next_number, results, ready, shown, token, expires),
            locale,
        )

    async def archive(
        self,
        policy: AccessPolicy,
        page_id: UUID,
        *,
        archive_token: str,
        confirm: bool,
        on_commit: CommitHook[ArchivedPage] | None = None,
    ) -> ArchivedPage:
        """Seal the page the token was issued for (API_SPECIFICATION.md §9.2; dossier §6.6).

        One transaction: the document and the page are locked (INV-2), the draft is read again
        and must be the one the person previewed (`draft_hash`), the checks are run again
        (INV-11), the page is sealed and `PageArchived` is written (INV-1, INV-6)."""
        if not confirm:
            raise KimokoError(ErrorCode.ARCHIVE_CONFIRMATION_REQUIRED)
        organization_id, user_id = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            read = await self._read(uow, policy, page_id, lock=True)  # 404, 403, *_SEALED
            snapshot = read.snapshot
            claims = self._verify(archive_token, page_id, organization_id, user_id)
            if claims.data.get("draft_hash") != read.draft_hash:
                raise KimokoError(ErrorCode.ARCHIVE_TOKEN_STALE)
            preview = await self._preview_file(uow, snapshot, claims)
            done = await self._seal(uow, policy, read, preview, on_commit)
        return done

    async def archive_reviewed(
        self, policy: AccessPolicy, page_id: UUID, *, locale: str
    ) -> ArchivedPage:
        """Archive a draft nobody previews because its author reviewed it page by page (E7.3c,
        R12, §9.10): the same checks, the same PDF/A and the same seal as `preview` then `archive`,
        with no token. The draft is read, rendered outside any transaction, then read again under
        the lock: a draft that changed in between is refused (`ARCHIVE_TOKEN_STALE`)."""
        organization_id, user_id = _member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            loaded = await self._load(uow, policy, page_id)
        if loaded.rendition is None:
            refused = [r.code for r in loaded.prechecks if r.outcome is not CheckOutcome.PASSED]
            raise KimokoError(ErrorCode.ARCHIVE_PRECHECK_FAILED, extensions={"checks": refused})
        check, pdf, _ = await self._render(loaded.rendition, locale)
        if pdf is None:
            raise KimokoError(
                ErrorCode.ARCHIVE_PRECHECK_FAILED, extensions={"checks": [check.code]}
            )
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            record = await self._store_pdf(
                uow, loaded.snapshot, pdf, hashlib.sha256(pdf).hexdigest(), user_id
            )
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            read = await self._read(uow, policy, page_id, lock=True)  # 404, 403, *_SEALED
            if read.draft_hash != loaded.draft_hash:
                raise KimokoError(ErrorCode.ARCHIVE_TOKEN_STALE)
            assert read.snapshot.document.organization_id == organization_id
            return await self._seal(uow, policy, read, record, None)

    async def _seal(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        read: _Read,
        preview: FileRecord,
        on_commit: CommitHook[ArchivedPage] | None,
    ) -> ArchivedPage:
        """Checks again (INV-11), seal, `PageArchived`: the end of both ways of archiving."""
        organization_id, user_id = _member(policy)
        actor = AuditActor.of(policy.context)
        snapshot = read.snapshot
        # The PDF/A was produced and validated for this very draft.
        settled = (*read.prechecks, PrecheckResult(PDFA_CHECK, CheckOutcome.PASSED))
        if not can_archive(settled):
            refused = [r.code for r in settled if r.outcome is not CheckOutcome.PASSED]
            raise KimokoError(ErrorCode.ARCHIVE_PRECHECK_FAILED, extensions={"checks": refused})
        sealed = await self._sealer.seal(uow, actor, snapshot, preview, sealed_by=user_id)
        await self._outbox.add(
            uow,
            actor,
            PageArchived(
                page_id=snapshot.page.id,
                document_id=snapshot.document.id,
                number=sealed.number,
                sealed_hash=sealed.sealed_hash,
            ),
        )
        who = await signatory(uow, organization_id, user_id)
        done = ArchivedPage(sealed, snapshot.document.title, user_id, who.display_name, who.orcid)
        if on_commit is not None:  # the replayable response commits with the seal
            await on_commit(uow, done)
        return done

    async def _render(
        self, rendition: RenditionPage, locale: str
    ) -> tuple[PrecheckResult, bytes | None, int]:
        """The PDF/A of the page and the verdict of the validator: `pdfa_valid`, the PDF (only if
        valid) and its page count."""
        try:
            async with asyncio.timeout(self._timeout):
                rendered = await self._renderer.render_counted(rendition, page_labels(locale))
                report = await self._validator.validate(rendered.pdf)
        except (TimeoutError, RenditionError) as exc:
            if isinstance(exc, TimeoutError) or exc.code == "timeout":
                raise KimokoError(
                    ErrorCode.PREVIEW_TIMEOUT, extensions={"retry_after": _RETRY_AFTER_SECONDS}
                ) from None
            outcome = CheckOutcome.FAILED if exc.code in _USER_FAULTS else CheckOutcome.ERROR
            return _pdfa(outcome), None, 0
        if report.is_valid:
            return (
                PrecheckResult(PDFA_CHECK, CheckOutcome.PASSED),
                rendered.pdf,
                rendered.page_count,
            )
        outcome = CheckOutcome.FAILED if report.outcome == "failed" else CheckOutcome.ERROR
        return _pdfa(outcome), None, 0

    def previewed_digest(
        self, token: str, page_id: UUID, organization_id: UUID, user_id: UUID
    ) -> str | None:
        """The digest of the PDF a valid token of this person names for this page, else `None`."""
        try:
            claims = self._verify(token, page_id, organization_id, user_id)
        except KimokoError:
            return None
        digest = claims.data.get("preview_sha256")
        return digest if isinstance(digest, str) else None

    def _verify(
        self, token: str, page_id: UUID, organization_id: UUID, user_id: UUID
    ) -> ActionClaims:
        if self._tokens is None:
            raise KimokoError(ErrorCode.ARCHIVE_TOKEN_INVALID)
        try:
            claims = self._tokens.verify(
                token, ActionPurpose.ARCHIVE, organization_id=organization_id, user_id=user_id
            )
        except InvalidActionTokenError:
            raise KimokoError(ErrorCode.ARCHIVE_TOKEN_INVALID) from None
        if claims.data.get("page_id") != str(page_id):
            raise KimokoError(ErrorCode.ARCHIVE_TOKEN_INVALID)
        return claims

    async def _preview_file(
        self, uow: UnitOfWork, snapshot: DraftSnapshot, claims: ActionClaims
    ) -> FileRecord:
        """The file the token names, which is exactly what will be sealed (R5): the rendition the
        preview wrote for this page, clean, whose digest is the one the person was shown."""
        organization_id = snapshot.document.organization_id
        invalid = KimokoError(ErrorCode.ARCHIVE_TOKEN_INVALID)
        try:
            record = await self._files.get(
                uow, organization_id, UUID(claims.data.get("preview_file_id", ""))
            )
        except (KimokoError, ValueError):
            raise invalid from None
        scope = f"{organization_id}/{snapshot.document.id}/{snapshot.page.id}/"
        if (
            record.bucket is not Bucket.WORKING
            or record.role is not FileRole.ARCHIVAL_RENDITION
            or record.scan_state is not ScanState.CLEAN
            or not record.object_key.startswith(scope)
            or record.sha256 != claims.data.get("preview_sha256")
        ):
            raise invalid
        return record

    # --- Steps -----------------------------------------------------------------------------

    async def _read(
        self, uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, *, lock: bool = False
    ) -> _Read:
        snapshot = await read_draft_snapshot(uow, policy, page_id, lock=lock)
        total = sum(
            b.file.size_bytes for b in snapshot.blocks if b.file is not None
        )  # clear sizes, before anything is decrypted
        if total > self._max_bytes:
            raise KimokoError(ErrorCode.PAGE_TOO_LARGE)
        prechecks = run_prechecks(*_precheck_inputs(snapshot))
        return _Read(snapshot, prechecks, draft_hash(_content(snapshot)))

    async def _load(self, uow: UnitOfWork, policy: AccessPolicy, page_id: UUID) -> _Loaded:
        read = await self._read(uow, policy, page_id)
        snapshot, prechecks = read.snapshot, read.prechecks
        settled = {r.code: r.outcome for r in prechecks}
        renderable = (
            settled["files_clean"] is CheckOutcome.PASSED
            and settled["at_least_one_block"] is CheckOutcome.PASSED
        )
        rendition = await self._rendition(uow, snapshot) if renderable else None
        return _Loaded(snapshot, prechecks, read.draft_hash, rendition)

    async def _rendition(self, uow: UnitOfWork, snapshot: DraftSnapshot) -> RenditionPage:
        organization_id = snapshot.document.organization_id
        dek = await self._keys.dek(uow, organization_id)
        blocks: list[RenditionBlock] = []
        for view in snapshot.blocks:
            record = view.record
            file: RenditionFile | None = None
            if record.file_id is not None:
                stored = snapshot.files[record.file_id]
                content = b"".join(
                    [
                        chunk
                        async for chunk in decrypt_stream(
                            dek,
                            self._store.get_stream(stored.bucket, stored.object_key),
                            context=object_context(stored.bucket, stored.object_key),
                        )
                    ]
                )
                if hashlib.sha256(content).hexdigest() != stored.sha256:
                    raise KimokoError(ErrorCode.INTERNAL_ERROR)  # the store is inconsistent
                file = RenditionFile(stored.media_type, stored.sha256, len(content), content)
            blocks.append(
                RenditionBlock(
                    position=record.position,
                    type=record.type,
                    language=record.language,
                    caption=record.caption,
                    text_content=record.text_content,
                    file=file,
                )
            )
        page = snapshot.page
        return RenditionPage(
            title=page.title,
            language=snapshot.document.language,
            date_start=page.page_date_start,
            date_end=page.page_date_end,
            date_precision=page.date_precision,
            author_label=page.author_label,
            section_label=page.section_label,
            blocks=tuple(blocks),
        )

    async def _store_preview(
        self,
        uow: UnitOfWork,
        policy: AccessPolicy,
        snapshot: DraftSnapshot,
        pdf: bytes,
        sha256: str,
        user_id: UUID,
    ) -> tuple[UUID, tuple[str, datetime]]:
        """Store the PDF (`_store_pdf`) and link it for the person to download."""
        record = await self._store_pdf(uow, snapshot, pdf, sha256, user_id)
        link = await self._downloads.issue(
            uow,
            AuditActor.of(policy.context),
            snapshot.document.organization_id,
            record.id,
            filename="apercu-page.pdf",
            ttl=LINK_TTL,
        )
        return record.id, (link.token, link.expires_at)

    async def _store_pdf(
        self, uow: UnitOfWork, snapshot: DraftSnapshot, pdf: bytes, sha256: str, user_id: UUID
    ) -> FileRecord:
        """Encrypt the PDF under its content-addressed key in `working` and record it."""
        organization_id = snapshot.document.organization_id
        key = content_key(
            organization_id,
            snapshot.document.id,
            snapshot.page.id,
            role=FileRole.ARCHIVAL_RENDITION,
            sha256=sha256,
            extension="pdf",
        )
        dek = await self._keys.dek(uow, organization_id)
        await self._files.hold(uow, organization_id, Bucket.WORKING, key)
        with contextlib.suppress(ObjectExistsError):  # same content, same object
            await self._store.put_stream(
                Bucket.WORKING,
                key,
                encrypt_stream(dek, _one(pdf), context=object_context(Bucket.WORKING, key)),
                content_type="application/pdf",
            )
        record = await self._files.record(
            uow,
            organization_id,
            bucket=Bucket.WORKING,
            key=key,
            role=FileRole.ARCHIVAL_RENDITION,
            media_type="application/pdf",
            size_bytes=encrypted_size(len(pdf)),
            sha256=sha256,
            encryption="org_dek",
            created_by=user_id,
        )
        # Produced and validated by Kimoko itself: no antivirus pass needed (ADR 0029).
        if record.scan_state is not ScanState.CLEAN:
            await self._files.set_scan_state(uow, organization_id, record.id, ScanState.CLEAN)
        return record


def _pdfa(outcome: CheckOutcome) -> PrecheckResult:
    key = "failed" if outcome is CheckOutcome.FAILED else "error"
    return PrecheckResult(PDFA_CHECK, outcome, f"archiving.preview.pdfa_valid.{key}")


def message_of(result: PrecheckResult, locale: str) -> str | None:
    if result.message_key is None:
        return None
    return i18n.translate(result.message_key, locale, **result.params)


async def _one(value: bytes) -> AsyncIterator[bytes]:
    yield value


def _member(policy: AccessPolicy) -> tuple[UUID, UUID]:
    context = policy.context
    if context.organization_id is None or context.user_id is None:
        raise KimokoError(ErrorCode.ORGANIZATION_REQUIRED)
    return context.organization_id, context.user_id


def _precheck_inputs(
    snapshot: DraftSnapshot,
) -> tuple[PrecheckPage, list[PrecheckBlock], list[PrecheckConsent]]:
    page = snapshot.page
    blocks: list[PrecheckBlock] = []
    consents = [_consent(c.record, c.valid) for c in snapshot.page_consents]
    for view in snapshot.blocks:
        record = view.record
        stored = None if record.file_id is None else snapshot.files.get(record.file_id)
        blocks.append(
            PrecheckBlock(
                id=record.id,
                type=record.type,
                sensitivity=record.sensitivity,
                sacred_archive_requested=record.sacred_archive_requested,
                text_plain=record.text_plain,
                has_source=bool(view.sources),
                file=None
                if stored is None
                else PrecheckFile(stored.media_type, stored.scan_state.value),
            )
        )
        consents.extend(_consent(c.record, c.valid) for c in view.consents)
    return (
        PrecheckPage(
            page.title, page.date_precision, page.page_date_start, page.author_label,
            page.unsourced_accepted,
        ),
        blocks,
        consents,
    )  # fmt: skip


def _consent(record: ConsentRecord, valid: bool) -> PrecheckConsent:
    return PrecheckConsent(
        block_id=record.block_id,
        subject_kind=record.subject_kind,
        consent_type=record.consent_type,
        scope=record.scope,
        has_proof=record.proof_file_id is not None,
        valid=valid,
    )


def _content(snapshot: DraftSnapshot) -> DraftContent:
    page = snapshot.page
    blocks = tuple(
        DraftBlock(
            id=v.record.id,
            position=v.record.position,
            type=v.record.type,
            language=v.record.language,
            caption=v.record.caption,
            text_content=v.record.text_content,
            file_sha256=None if v.file is None else v.file.sha256,
            sensitivity=v.record.sensitivity,
            sacred_archive_requested=v.record.sacred_archive_requested,
            source_ids=tuple((s.source.record.id, s.locator) for s in v.sources),
        )
        for v in snapshot.blocks
    )
    every = [*snapshot.page_consents, *(c for v in snapshot.blocks for c in v.consents)]
    return DraftContent(
        page_id=page.id,
        document_id=page.document_id,
        title=page.title,
        section_label=page.section_label,
        date_start=page.page_date_start,
        date_end=page.page_date_end,
        date_precision=page.date_precision,
        author_label=page.author_label,
        unsourced_accepted=page.unsourced_accepted,
        corrects_page_id=page.corrects_page_id,
        blocks=blocks,
        consents=tuple(
            DraftConsent(
                c.record.id, c.record.block_id, c.record.subject_kind, c.record.consent_type,
                c.record.scope, c.record.proof_file_id, c.valid,
            )
            for c in every
        ),
    )  # fmt: skip
