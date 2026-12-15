"""The clear content of the files of an archived page, as it was sealed (E6.1b, E6.3a; ADR 0040).

A file is read from `archive`, decrypted with the key of the page and compared with its recorded
hash (`FixityService.examine`) before anything is made of it: an object that changed is never
indexed or reduced, it is kept in `failed` for the caller to report (journal and `FixityFailed`),
once every file is read, so that the lock of the journal chain is not held while objects are read.
Each file is read once per run, whatever the number of blocks using it.
"""

from __future__ import annotations

from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.storage.api import FixityOutcome, FixityService, PageKeys

__all__ = ["SealedFileUnavailableError", "SealedReader"]


class SealedFileUnavailableError(RuntimeError):
    """The store or the key service could not be reached: the job fails and is retried."""


class SealedReader:
    def __init__(self, fixity: FixityService | None, keys: PageKeys | None) -> None:
        self._fixity = fixity
        self._keys = keys
        self.contents: dict[UUID, bytes | None] = {}
        self.failed: list[FixityOutcome] = []

    async def content(
        self, uow: UnitOfWork, organization_id: UUID, page_id: UUID, file_id: UUID
    ) -> bytes | None:
        """The clear content, or `None` if it is not what was sealed (altered, missing)."""
        if file_id in self.contents:
            return self.contents[file_id]
        fixity, keys = self._fixity, self._keys
        if fixity is None or keys is None:
            return None

        async def page_key() -> bytes:
            return await keys.dek(uow, organization_id, page_id)

        result = await fixity.examine(
            uow, organization_id, file_id, data_key=page_key, keep_content=True
        )
        if result.outcome == "error":
            raise SealedFileUnavailableError(f"cannot read file {file_id}")
        content = result.content if result.ok else None
        if content is None:
            self.failed.append(result)  # altered, missing or unreadable: never used
        self.contents[file_id] = content
        return content
