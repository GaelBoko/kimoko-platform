"""Reading the seal of a page, for `documents` (port `PageSeals`; E5.9)."""

from __future__ import annotations

from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.archiving.repositories import seal
from kimoko.modules.documents.api import PageSeal
from kimoko.modules.identity.api import signatory

__all__ = ["RecordedSeals"]


class RecordedSeals:
    async def read(self, uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> PageSeal | None:
        record = await seal.read_page_seal(uow.session, organization_id, page_id)
        if record is None:
            return None
        who = await signatory(uow, organization_id, record.sealed_by)
        return PageSeal(
            record.manifest_sha256,
            record.sealed_at,
            record.sealed_by,
            who.display_name,
            who.orcid,
            record.manifest_version,
        )
