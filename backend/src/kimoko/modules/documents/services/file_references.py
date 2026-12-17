"""The files the content of `documents` still points at, drafts and revoked consents included.
For the purge of `working` (E5.7b, ADR 0038): a system read, no member and no rights involved."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.documents.repositories import file_references
from kimoko.modules.provenance.api import consents

__all__ = ["referenced_files"]


async def referenced_files(
    uow: UnitOfWork, organization_id: UUID, file_ids: Sequence[UUID]
) -> set[UUID]:
    """Those of `file_ids` that a block, a page or a consent points at."""
    used = await file_references.among(uow.session, organization_id, file_ids)
    return used | await consents.proofs_among(uow.session, organization_id, file_ids)
