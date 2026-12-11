"""The documents side of the grouped archiving (E5.6): the selected pages as the person sees
them, and a page that is already archived."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.modules.documents.repositories import pages
from kimoko.modules.documents.repositories.pages import PageRecord
from kimoko.modules.documents.services.common import (
    load_target,
    member,
    read_document,
    read_page,
)

__all__ = ["ArchivedColumns", "read_archived_page", "read_bulk_selection"]


@dataclass(frozen=True, slots=True)
class ArchivedColumns:
    number: int
    sealed_hash: str
    archival_file_id: UUID


async def read_bulk_selection(
    uow: UnitOfWork, policy: AccessPolicy, document_id: UUID, page_ids: Sequence[UUID]
) -> list[PageRecord]:
    """The pages in the order of `page_ids`, after `document.read` (`404`, also for a page of
    another document) and `page.archive` (`403`). A sealed document is `DOCUMENT_SEALED`.

    The document is locked while reading: an archiving that ran in between would shift the
    ranks of the drafts and make a correct selection look out of order."""
    document = await read_document(uow, policy, document_id, lock=True)
    policy.require(Permission.PAGE_ARCHIVE, await load_target(uow, document))
    if document.state == "sealed":
        raise KimokoError(ErrorCode.DOCUMENT_SEALED)
    found: list[PageRecord] = []
    for page_id in page_ids:
        page = await read_page(uow, policy, page_id)
        if page.document_id != document_id:
            raise NotFoundError()
        found.append(page)
    return found


async def read_archived_page(
    uow: UnitOfWork, policy: AccessPolicy, page_id: UUID
) -> ArchivedColumns | None:
    """The seal columns of a page the caller may read, `None` if it is not archived."""
    organization_id, _ = member(policy)
    await read_page(uow, policy, page_id)  # 404
    row = await pages.seal_columns(uow.session, organization_id, page_id)
    return None if row is None else ArchivedColumns(*row)
