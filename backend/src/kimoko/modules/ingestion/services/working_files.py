"""The port `FileUse` of the purge of `working` (E5.7b, ADR 0038): what the content still points
at (`documents`) and what somebody uploaded recently, attached or not. A system read: it sees the
uploads of every member."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.documents.api import referenced_files
from kimoko.modules.ingestion.repositories import uploads

__all__ = ["WorkingFileUse"]


class WorkingFileUse:
    async def referenced(
        self, uow: UnitOfWork, organization_id: UUID, file_ids: Sequence[UUID]
    ) -> set[UUID]:
        return await referenced_files(uow, organization_id, file_ids)

    async def uploaded_since(
        self, uow: UnitOfWork, organization_id: UUID, file_ids: Sequence[UUID], since: datetime
    ) -> set[UUID]:
        return await uploads.sent_since(uow.session, organization_id, file_ids, since)
