"""The documents side of a publication request (E10.2a): the document read with the rights of the
caller, and the pages and blocks its scope is resolved against.

`publication` decides who may ask (`publication.request`) and what the scope means; `documents`
holds the tables."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.policies import DocumentTarget
from kimoko.modules.documents.repositories import documents
from kimoko.modules.documents.repositories.catalog import (
    CatalogBlock,
    CatalogPage,
    block_texts,
    blocks_of,
    pages_of,
)
from kimoko.modules.documents.services.common import load_target, read_document

__all__ = [
    "PublishableDocument",
    "ScopeCatalog",
    "read_block_texts",
    "read_publishable_document",
    "read_scope_catalog",
]


@dataclass(frozen=True, slots=True)
class PublishableDocument:
    id: UUID
    organization_id: UUID
    slug: str
    title: str
    state: str
    target: DocumentTarget
    sealed_at: datetime | None = None  # for the index of an export (E13.4b)


@dataclass(frozen=True, slots=True)
class ScopeCatalog:
    pages: tuple[CatalogPage, ...]
    blocks: tuple[CatalogBlock, ...]


async def read_publishable_document(
    uow: UnitOfWork, policy: AccessPolicy, document_id: UUID, *, lock: bool = False
) -> PublishableDocument:
    """The document, readable by the caller (`404` otherwise), with the target the rights rule of
    the publication decides on. `lock` serialises with a page being added or archived."""
    record = await read_document(uow, policy, document_id, lock=lock)
    target = await load_target(uow, record)
    return PublishableDocument(
        record.id,
        record.organization_id,
        record.slug,
        record.title,
        record.state,
        target,
        await documents.sealed_at(uow.session, record.organization_id, record.id),
    )


async def read_scope_catalog(
    uow: UnitOfWork, organization_id: UUID, document_id: UUID
) -> ScopeCatalog:
    """Every page of the document (drafts included, to tell a named draft from an unknown page)
    and every block. The caller read the document and holds `publication.request`."""
    pages = await pages_of(uow.session, organization_id, document_id)
    blocks = await blocks_of(uow.session, organization_id, document_id)
    return ScopeCatalog(tuple(pages), tuple(blocks))


async def read_block_texts(
    uow: UnitOfWork, organization_id: UUID, block_ids: Sequence[UUID]
) -> dict[UUID, str]:
    """The typed text of blocks, for the checks of a publication (the text never leaves them)."""
    return await block_texts(uow.session, organization_id, block_ids)
