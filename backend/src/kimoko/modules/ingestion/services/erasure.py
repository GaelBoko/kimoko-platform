"""What was derived from a page whose key is erased, deleted (E12.4c, decision A, ADR 0091; H-02).

The recognised text (`page_text`, which is also the entry of the private full-text index), the
positions of its words and the derivatives (`block_derivative`: thumbnails, light copies, audio)
are encrypted with the key of the organisation, not the one of the page (H-20, ADR 0043): erasing
the page's key leaves them readable. They are deleted here, in one transaction: the rows, then the
objects of the bucket `derivatives`. The database refuses the deletion for any other page
(`trg_page_text_erasure`, `trg_block_derivative_erasure`). The bucket `archive` is never touched.

Option 2 (decision of Gael of 28/12/2026, ADR 0091): the text typed into the blocks of the page
(`text_plain`, `caption`, `text_content`) is emptied in the same transaction, through `documents`;
`trg_a_block_immutable` allows it only here. The seal and its fingerprints stay as they were.

The records of the files (`file_object`) stay, as for every file (E3.1): an identifier, a size and
a SHA-256, never the content. An object already gone is not an error: run again after a failure,
it deletes what is left.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.modules.documents.api import erase_page_texts
from kimoko.modules.ingestion.repositories import block_derivative, page_text
from kimoko.modules.storage.api import Bucket, ObjectStore, file_records

__all__ = ["DerivedErasure", "ErasedDerivatives"]


@dataclass(frozen=True, slots=True)
class ErasedDerivatives:
    blocks: int
    texts: int
    derivatives: int
    files: int


class DerivedErasure:
    def __init__(self, store: ObjectStore) -> None:
        self._store = store

    async def erase(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        *,
        page_id: UUID,
        withdrawal_id: UUID,
    ) -> ErasedDerivatives:
        emptied = await erase_page_texts(uow, organization_id, page_id)
        texts, layouts = await page_text.erase_of_page(uow.session, organization_id, page_id)
        derivatives, made = await block_derivative.erase_of_page(
            uow.session, organization_id, page_id
        )
        records = await file_records(uow, organization_id, sorted(layouts | made))
        stored = [r for r in records.values() if r.bucket is Bucket.DERIVATIVES]
        for record in stored:  # last: a failure rolls the rows back and the job is retried
            await self._store.delete(Bucket.DERIVATIVES, record.object_key)
        erased = ErasedDerivatives(emptied, texts, derivatives, len(stored))
        await AuditLog().append(
            uow,
            actor,
            AuditOperation.PAGE_DERIVATIVES_ERASED,
            "page",
            page_id,
            {
                "withdrawal_id": str(withdrawal_id),
                "blocks": erased.blocks,
                "texts": erased.texts,
                "derivatives": erased.derivatives,
                "files": erased.files,
            },
        )
        return erased
