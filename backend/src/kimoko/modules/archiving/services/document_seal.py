"""Seal a document (E8.1, P6; R9, DOM-06, DOM-09, INV-10, INV-6; API_SPECIFICATION.md §9.5).

One transaction. The document is read with the rights of the caller and locked (`404`, `403`,
`DOCUMENT_SEALED`). Then, in this order:

1. the confirmation « SCELLER {slug} » (`422`);
2. an import under way (`409 IMPORT_IN_PROGRESS`: its pages would be refused one by one, ADR 0051);
3. the drafts that remain (`409 DRAFT_PAGES_REMAIN`, naming those the caller may see);
4. the lack of any archived page (`409 NO_ARCHIVED_PAGE`).

Then the document is sealed, `DOCUMENT_SEALED` is journalled and `DocumentSealed` goes to the
outbox. The trigger of the database refuses the same cases. The lock of the document is the one
every page creation and every archiving takes first, so no page slips in between the checks and
the seal.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.core.events import Outbox
from kimoko.core.idempotency import CommitHook
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.archiving.events import DocumentSealed
from kimoko.modules.archiving.repositories import imports
from kimoko.modules.documents.api import lock_for_seal, mark_document_sealed, seal_state
from kimoko.modules.identity.api import signatory

__all__ = ["DocumentSealService", "SealedDocument", "confirmation_text"]


def confirmation_text(slug: str) -> str:
    """What the person types to seal (DOM-09: no page follows, an erratum included)."""
    return f"SCELLER {slug}"


@dataclass(frozen=True, slots=True)
class SealedDocument:
    document_id: UUID
    sealed_at: datetime
    sealed_by_id: UUID
    sealed_by_name: str
    page_count: int


class DocumentSealService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self._audit = AuditLog()

    async def seal(
        self,
        policy: AccessPolicy,
        document_id: UUID,
        *,
        confirmation: str,
        on_commit: CommitHook[SealedDocument] | None = None,
    ) -> SealedDocument:
        async with UnitOfWork(self._sessions, policy.context.db_scope()) as uow:
            target = await lock_for_seal(uow, policy, document_id)
            if confirmation.strip() != confirmation_text(target.slug):
                raise KimokoError(
                    ErrorCode.SEAL_CONFIRMATION_INVALID,
                    field_errors=[FieldError("confirmation", "INVALID", "invalid")],
                )
            organization_id = target.organization_id
            if await imports.has_active(uow.session, organization_id, document_id):
                raise KimokoError(ErrorCode.IMPORT_IN_PROGRESS)
            state = await seal_state(uow, policy, target)
            if state.has_drafts:
                raise KimokoError(
                    ErrorCode.DRAFT_PAGES_REMAIN,
                    extensions={"draft_page_ids": [str(i) for i in state.draft_page_ids]},
                )
            if state.archived_pages == 0:
                raise KimokoError(ErrorCode.NO_ARCHIVED_PAGE)
            at = clock.now()
            await mark_document_sealed(uow, policy, target, at=at)
            actor = AuditActor.of(policy.context)
            user_id = policy.context.user_id
            assert user_id is not None  # `document.seal` is a member's right
            await self._audit.append(
                uow,
                actor,
                AuditOperation.DOCUMENT_SEALED,
                "document",
                document_id,
                {"page_count": state.archived_pages},
            )
            await Outbox().add(
                uow, actor, DocumentSealed(document_id=document_id, page_count=state.archived_pages)
            )
            who = await signatory(uow, organization_id, user_id)
            done = SealedDocument(document_id, at, user_id, who.display_name, state.archived_pages)
            if on_commit is not None:
                await on_commit(uow, done)
        return done
