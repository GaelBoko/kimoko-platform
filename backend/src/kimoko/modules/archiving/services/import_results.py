"""What archiving does with the result of a conversion (E7.2c; R11; ADR 0047, 0049).

`ingestion` converts and announces `ImportConverted` or `ImportConversionFailed`; this service
applies the result to the tables of `archiving`, in the transaction of the handler, with one journal
entry. The import must be `converting`: an import that already left that state (the event was
handled before, or the import was settled otherwise) is left as it is and nothing is written.
No page is created or touched here: pages are archived only on acceptance (E7.3, INV-1).
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.modules.archiving.domain.imports import ImportState, require_transition
from kimoko.modules.archiving.repositories import imports

__all__ = ["ImportConversionResults"]


class ImportConversionResults:
    def __init__(self, audit: AuditLog | None = None) -> None:
        self._audit = audit or AuditLog()

    async def converted(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        import_id: UUID,
        *,
        rendition_file_id: UUID,
        engine: str,
        page_rendition_file_ids: Sequence[UUID],
        page_preview_file_ids: Sequence[UUID],
    ) -> bool:
        """Record the previews and wait for the review; `False` if the import is no longer
        `converting`."""
        count = len(page_rendition_file_ids)
        if count < 1 or count != len(page_preview_file_ids):
            raise ValueError("an import is converted into as many previews as pages, at least one")
        if not await self._converting(uow, organization_id, import_id, ImportState.AWAITING_REVIEW):
            return False
        for index, (rendition, preview) in enumerate(
            zip(page_rendition_file_ids, page_preview_file_ids, strict=True), start=1
        ):
            await imports.insert_preview(
                uow.session,
                organization_id,
                import_id,
                index=index,
                rendition_file_id=rendition,
                preview_file_id=preview,
            )
        await imports.mark_converted(
            uow.session,
            organization_id,
            import_id,
            rendition_file_id=rendition_file_id,
            engine=engine,
            page_count=count,
        )
        await self._audit.append(
            uow,
            actor,
            AuditOperation.IMPORT_CONVERTED,
            "imported_file",
            import_id,
            {"page_count": count, "conversion_engine": engine},
        )
        return True

    async def failed(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        import_id: UUID,
        *,
        error_code: str,
    ) -> bool:
        """`False` if the import is not `converting`."""
        if not await self._converting(uow, organization_id, import_id, ImportState.FAILED):
            return False
        await imports.mark_failed(uow.session, organization_id, import_id, code=error_code)
        await self._audit.append(
            uow,
            actor,
            AuditOperation.IMPORT_CONVERSION_FAILED,
            "imported_file",
            import_id,
            {"error_code": error_code},
        )
        return True

    async def _converting(
        self, uow: UnitOfWork, organization_id: UUID, import_id: UUID, target: ImportState
    ) -> bool:
        state = await imports.lock_state(uow.session, organization_id, import_id)
        if state is None:  # not of this organisation, or not there: a defect of the event
            raise LookupError("import to convert not found")
        if state is not ImportState.CONVERTING:
            return False
        require_transition(state, target)
        return True
