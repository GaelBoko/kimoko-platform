"""The documents side of an import (E7.3a; R13, INV-10; ADR 0047).

`archiving` owns the import and runs its transaction; it asks `documents`, through the facade, for
the document the pages will go to. Both functions work inside the caller's transaction, so a file
that is refused leaves no document behind.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core import ids
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.domain.blocks import validate_metadata
from kimoko.modules.documents.domain.documents import slug_candidates, slugify, validate_fields
from kimoko.modules.documents.domain.pages import PageDate, validate_labels
from kimoko.modules.documents.repositories import blocks, documents, pages
from kimoko.modules.documents.services.common import (
    journal,
    load_target,
    member,
    read_document,
)
from kimoko.modules.storage.api import file_records

__all__ = [
    "ImportDocument",
    "add_imported_draft",
    "create_import_document",
    "document_brief",
    "lock_import_document",
]


@dataclass(frozen=True, slots=True)
class ImportDocument:
    id: UUID
    title: str
    author_id: UUID


async def create_import_document(
    uow: UnitOfWork,
    policy: AccessPolicy,
    *,
    title: str,
    description: str | None,
    audit: AuditLog | None = None,
) -> ImportDocument:
    """A new document of origin `import`, authored by the caller (`document.create`)."""
    policy.require(Permission.DOCUMENT_CREATE)
    organization_id, user_id = member(policy)
    title = title.strip()
    validate_fields(title=title, description=description)
    document_id = ids.new_id()
    slug = await documents.free_slug(uow.session, organization_id, slug_candidates(slugify(title)))
    await documents.insert(
        uow.session,
        document_id=document_id,
        organization_id=organization_id,
        slug=slug,
        title=title,
        description=description,
        author_id=user_id,
        is_institutional=False,
        internal_visibility="org",
        language="fr",
        category=None,
        doc_type=None,
        continues_document_id=None,
        origin="import",
    )
    await (audit or AuditLog()).append(
        uow,
        AuditActor.of(policy.context),
        AuditOperation.DOCUMENT_CREATED,
        "document",
        document_id,
        {"origin": "import", "institutional": False},
    )
    return ImportDocument(document_id, title, user_id)


async def lock_import_document(
    uow: UnitOfWork, policy: AccessPolicy, document_id: UUID
) -> ImportDocument:
    """An existing document the caller may add archived pages to: read with the rights (`404`),
    then `page.archive` (`403`); a sealed document takes no page (INV-10)."""
    record = await read_document(uow, policy, document_id, lock=True)
    policy.require(Permission.PAGE_ARCHIVE, await load_target(uow, record))
    if record.state == "sealed":
        raise KimokoError(ErrorCode.DOCUMENT_SEALED)
    return ImportDocument(record.id, record.title, record.author_id)


async def document_brief(
    uow: UnitOfWork, organization_id: UUID, document_id: UUID
) -> ImportDocument | None:
    """Title and author, for the defaults of an import page (DOM-10). No rights rule: the caller
    holds a right on the import that points at the document."""
    found = await documents.brief(uow.session, organization_id, document_id)
    return None if found is None else ImportDocument(document_id, found[0], found[1])


_BLOCK_TYPES = (("application/pdf", "pdf"), ("image/", "image"))


async def add_imported_draft(
    uow: UnitOfWork,
    policy: AccessPolicy,
    document_id: UUID,
    *,
    title: str,
    page_date: PageDate,
    author_label: str,
    unsourced_accepted: bool,
    sensitivity: str,
    file_id: UUID,
) -> UUID:
    """The page an accepted import will archive (R12, DOM-10): a draft at the end of the document
    with one block, `pdf` or `image`, that carries the converted page. The document is locked and
    must take pages (`page.archive`, INV-10); the rendition is not a file the caller uploaded, so
    the block is attached directly: the table still demands a clean file of the organisation."""
    organization_id, user_id = member(policy)
    record = await read_document(uow, policy, document_id, lock=True)
    policy.require(Permission.PAGE_ARCHIVE, await load_target(uow, record))
    if record.state == "sealed":
        raise KimokoError(ErrorCode.DOCUMENT_SEALED)
    validate_labels(title=title, section_label=None, author_label=author_label)
    found = (await file_records(uow, organization_id, [file_id])).get(file_id)
    kind = None
    if found is not None:
        kind = next((t for prefix, t in _BLOCK_TYPES if found.media_type.startswith(prefix)), None)
    if kind is None:
        raise KimokoError(ErrorCode.INTERNAL_ERROR)  # a conversion produced something else
    validate_metadata(caption=None, language=None, sensitivity=sensitivity, sacred_requested=False)
    page_id = ids.new_id()
    await pages.insert(
        uow.session,
        page_id=page_id,
        organization_id=organization_id,
        document_id=document_id,
        created_by=user_id,
        title=title,
        section_label=None,
        page_date=page_date,
        author_label=author_label,
        unsourced_accepted=unsourced_accepted,
    )
    await blocks.insert(
        uow.session,
        block_id=ids.new_id(),
        organization_id=organization_id,
        page_id=page_id,
        block_type=kind,
        text_content=None,
        text_plain=None,
        file_id=file_id,
        caption=None,
        language=record.language,
        sensitivity=sensitivity,
        sacred_archive_requested=False,
    )
    await journal(
        uow, policy, AuditOperation.PAGE_CREATED, "page", page_id,
        {"document_id": str(document_id), "blocks": 1, "origin": "import"},
    )  # fmt: skip
    return page_id
