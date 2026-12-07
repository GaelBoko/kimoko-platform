"""Who brought a block file in (E4.4): `documents` lets a member attach only their own upload.

A file identifier alone is not a right: without this, a member could hang someone else's private
file on a draft of theirs and read it there.
"""

from __future__ import annotations

from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.ingestion.repositories import uploads

__all__ = ["BlockFileUploads"]


class BlockFileUploads:
    async def uploaded_by(
        self, uow: UnitOfWork, organization_id: UUID, user_id: UUID, file_id: UUID
    ) -> bool:
        return await uploads.has_block_file(uow.session, organization_id, user_id, file_id)
