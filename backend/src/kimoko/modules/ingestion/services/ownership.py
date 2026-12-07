"""Who brought a file in (E4.4): `documents` lets a member attach only their own upload, as a
block file or a consent proof (E4.5c).

A file identifier alone is not a right: without this, a member could hang someone else's private
file on a draft of theirs and read it there.
"""

from __future__ import annotations

from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.ingestion.repositories import uploads

__all__ = ["OwnUploads"]


class OwnUploads:
    async def uploaded_by(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        user_id: UUID,
        file_id: UUID,
        *,
        purpose: str,
    ) -> bool:
        return await uploads.has_file(uow.session, organization_id, user_id, file_id, purpose)
