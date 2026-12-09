"""Consents of a page or of a block (API_SPECIFICATION.md §8.7; E4.5c; H-11, DB-13, ADR 0026).

`consent.manage` on a page the caller reads. A consent may also be added after archiving (it
allows a later publication) and is only ever revoked; those of a draft disappear with it. The name
of the subject is encrypted with the organisation key and given only by `list`: never by a page,
a creation (whose answer is kept for replays), the journal or an event.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.audit import AuditActor, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.repositories import blocks
from kimoko.modules.documents.repositories.pages import PageRecord
from kimoko.modules.documents.services.common import (
    UploadedFiles,
    journal,
    load_target,
    member,
    read_document,
    read_page,
)
from kimoko.modules.provenance.api import (
    ConsentRecord,
    ConsentRevoked,
    NewConsent,
    consents,
    invalid_field,
    is_valid,
    validate_consent,
)
from kimoko.modules.storage.api import FileRole, OrganizationKeys, ScanState, file_records

__all__ = ["ConsentService", "ConsentView", "delete_with_draft", "page_consents"]

_LABEL_CONTEXT = b"consent.subject_label:"


@dataclass(frozen=True, slots=True)
class ConsentView:
    record: ConsentRecord
    valid: bool  # neither revoked nor expired today
    subject_label: str | None = None  # `list` only


def _view(record: ConsentRecord, subject_label: str | None = None) -> ConsentView:
    valid = is_valid(record.revoked_at, record.expires_at, clock.now().date())
    return ConsentView(record, valid, subject_label)


async def page_consents(uow: UnitOfWork, policy: AccessPolicy, page_id: UUID) -> list[ConsentView]:
    """Without names, for whoever reads the page (checked by the caller)."""
    organization_id, _ = member(policy)
    return [_view(r) for r in await consents.of_page(uow.session, organization_id, page_id)]


async def delete_with_draft(
    uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, block_id: UUID | None = None
) -> None:
    """A deleted draft takes its consents along; the journal keeps their trace (ADR 0026)."""
    organization_id, _ = member(policy)
    for consent_id in await consents.delete(uow.session, organization_id, page_id, block_id):
        await journal(
            uow, policy, AuditOperation.CONSENT_DELETED_DRAFT, "consent", consent_id,
            {"page_id": str(page_id)},
        )  # fmt: skip


class ConsentService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        keys: OrganizationKeys,
        uploads: UploadedFiles,
    ) -> None:
        self._sessions = sessions
        self._keys = keys
        self._uploads = uploads

    async def record(
        self,
        policy: AccessPolicy,
        consent: NewConsent,
        *,
        page_id: UUID | None,
        block_id: UUID | None,
        on_commit: CommitHook[ConsentView] | None = None,
    ) -> ConsentView:
        organization_id, user_id = member(policy)
        if (page_id is None) == (block_id is None):
            raise invalid_field("page_id")
        validate_consent(consent)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            if block_id is not None:
                page_id = await blocks.page_of(uow.session, organization_id, block_id)
            if page_id is None:
                raise NotFoundError()
            await self._manage(uow, policy, page_id)
            if consent.proof_file_id is not None:
                await self._check_proof(uow, policy, consent.proof_file_id)
            consent_id = ids.new_id()
            await consents.insert(
                uow.session,
                consent_id=consent_id,
                organization_id=organization_id,
                page_id=page_id,
                block_id=block_id,
                subject_label_enc=await self._keys.seal(
                    uow,
                    organization_id,
                    consent.subject_label.strip().encode(),
                    context=_LABEL_CONTEXT + consent_id.bytes,
                ),
                declared_by=user_id,
                created_at=clock.now(),
                consent=consent,
            )
            await journal(
                uow, policy, AuditOperation.CONSENT_RECORDED, "consent", consent_id,
                _details(page_id, block_id)
                | {"consent_type": consent.consent_type, "scope": consent.scope},
            )  # fmt: skip
            view = await self._read(uow, organization_id, consent_id)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    async def list(
        self, policy: AccessPolicy, *, page_id: UUID | None, block_id: UUID | None
    ) -> Sequence[ConsentView]:
        """Of a page with its blocks, or of one block; with the names, for `consent.manage`."""
        organization_id, _ = member(policy)
        if (page_id is None) == (block_id is None):
            raise invalid_field("page_id")
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            if block_id is not None:
                page_id = await blocks.page_of(uow.session, organization_id, block_id)
            if page_id is None:
                raise NotFoundError()
            await self._manage(uow, policy, page_id, lock=False)
            views = []
            for record in await consents.of_page(uow.session, organization_id, page_id):
                if block_id is not None and record.block_id != block_id:
                    continue
                label = await self._keys.open(
                    uow,
                    organization_id,
                    record.subject_label_enc,
                    context=_LABEL_CONTEXT + record.id.bytes,
                )
                views.append(_view(record, label.decode()))
            return views

    async def revoke(
        self,
        policy: AccessPolicy,
        consent_id: UUID,
        *,
        on_commit: CommitHook[ConsentView] | None = None,
    ) -> ConsentView:
        organization_id, user_id = member(policy)
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            found = await consents.get(uow.session, organization_id, consent_id)
            if found is None:
                raise NotFoundError()
            await self._manage(uow, policy, found.page_id)
            current = await consents.get(uow.session, organization_id, consent_id)
            if current is None:  # its draft was deleted before the lock
                raise NotFoundError()
            if current.revoked_at is not None:
                raise KimokoError(ErrorCode.CONSENT_ALREADY_REVOKED)
            await consents.revoke(
                uow.session,
                organization_id,
                consent_id,
                revoked_by=user_id,
                revoked_at=clock.now(),
            )
            await journal(
                uow, policy, AuditOperation.CONSENT_REVOKED, "consent", consent_id,
                _details(current.page_id, current.block_id),
            )  # fmt: skip
            await Outbox().add(
                uow,
                AuditActor.of(policy.context),
                ConsentRevoked(
                    consent_id=consent_id, page_id=current.page_id, block_id=current.block_id
                ),
            )
            view = await self._read(uow, organization_id, consent_id)
            if on_commit is not None:
                await on_commit(uow, view)
        return view

    # --- Internals -------------------------------------------------------------------------

    async def _manage(
        self, uow: UnitOfWork, policy: AccessPolicy, page_id: UUID, *, lock: bool = True
    ) -> PageRecord:
        """The page is read with the rights (`404`), then `consent.manage` (`403`)."""
        found = await read_page(uow, policy, page_id)
        document = await read_document(uow, policy, found.document_id, lock=lock)
        page = await read_page(uow, policy, page_id, lock=lock)
        if page.state == "withdrawn":  # quarantine (H-02)
            raise NotFoundError()
        policy.require(Permission.CONSENT_MANAGE, await load_target(uow, document))
        return page

    async def _check_proof(self, uow: UnitOfWork, policy: AccessPolicy, file_id: UUID) -> None:
        """A clean consent proof uploaded by the caller; unknown and someone else's look alike."""
        organization_id, user_id = member(policy)
        record = (await file_records(uow, organization_id, [file_id])).get(file_id)
        if (
            record is None
            or record.role is not FileRole.CONSENT_PROOF
            or not await self._uploads.uploaded_by(
                uow, organization_id, user_id, file_id, purpose=record.role.value
            )
        ):
            raise invalid_field("proof_file_id", "UNKNOWN_FILE")
        if record.scan_state is not ScanState.CLEAN:
            raise KimokoError(ErrorCode.FILE_NOT_CLEAN)  # INV-11

    async def _read(self, uow: UnitOfWork, organization_id: UUID, consent_id: UUID) -> ConsentView:
        record = await consents.get(uow.session, organization_id, consent_id)
        if record is None:
            raise NotFoundError()
        return _view(record)


def _details(page_id: UUID, block_id: UUID | None) -> dict[str, str]:
    details = {"page_id": str(page_id)}
    if block_id is not None:
        details["block_id"] = str(block_id)
    return details
