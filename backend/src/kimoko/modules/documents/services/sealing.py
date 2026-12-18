"""The documents side of sealing a document (E8.1; R9, DOM-06, INV-10, DB-23).

`archiving` decides and journals (it knows the imports under way); these functions read the document
with the rights of the caller, check `document.seal`, and write the seal. The trigger
`trg_a_document_sealed` repeats the rules in the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.repositories import documents, pages
from kimoko.modules.documents.services.common import load_target, member, read_document

__all__ = ["SealTarget", "lock_for_seal", "mark_document_sealed", "seal_state"]


@dataclass(frozen=True, slots=True)
class SealTarget:
    id: UUID
    organization_id: UUID
    slug: str


@dataclass(frozen=True, slots=True)
class SealState:
    draft_page_ids: list[UUID]  # the drafts the caller sees; a hidden one is not named (INV-9)
    has_drafts: bool  # all of them, seen or not
    archived_pages: int  # archived or withdrawn: a withdrawn page was archived (R8)


async def lock_for_seal(uow: UnitOfWork, policy: AccessPolicy, document_id: UUID) -> SealTarget:
    """The document, locked: readable (`404`), then `document.seal` (`403`), then not sealed yet
    (`DOCUMENT_SEALED`). The lock serialises this with every page added or archived (INV-10)."""
    record = await read_document(uow, policy, document_id, lock=True)
    policy.require(Permission.DOCUMENT_SEAL, await load_target(uow, record))
    if record.state == "sealed":
        raise KimokoError(ErrorCode.DOCUMENT_SEALED)
    return SealTarget(record.id, record.organization_id, record.slug)


async def seal_state(uow: UnitOfWork, policy: AccessPolicy, target: SealTarget) -> SealState:
    drafts, archived = await pages.seal_counts(uow.session, target.organization_id, target.id)
    visible = await pages.draft_ids(uow.session, policy, target.organization_id, target.id)
    return SealState(visible, drafts > 0, archived)


async def mark_document_sealed(
    uow: UnitOfWork, policy: AccessPolicy, target: SealTarget, *, at: datetime
) -> None:
    _, user_id = member(policy)
    await documents.mark_sealed(uow.session, target.organization_id, target.id, by=user_id, at=at)
