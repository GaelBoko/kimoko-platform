"""`app.imported_file` and `app.import_page_preview` as the conversion writes them (E7.2c;
DATABASE_DESIGN.md §11, ADR 0047). The only code of `archiving` that knows the two tables; the
service of the review and acceptance (E7.3) extends it."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.archiving.domain.imports import ImportState

__all__ = ["insert_preview", "lock_state", "mark_converted", "mark_failed"]

_LOCK = text(
    "SELECT state::text FROM app.imported_file WHERE id = :id AND organization_id = :org FOR UPDATE"
)
_PREVIEW = text(
    "INSERT INTO app.import_page_preview (imported_file_id, organization_id, page_index,"
    " rendition_file_id, preview_file_id)"
    " VALUES (:import, :org, :index, :rendition, :preview)"
)
_CONVERTED = text(
    "UPDATE app.imported_file SET state = 'awaiting_review', rendition_file_id = :rendition,"
    " conversion_engine = :engine, page_count = :pages"
    " WHERE id = :id AND organization_id = :org"
)
_FAILED = text(
    "UPDATE app.imported_file SET state = 'failed', error_code = :code"
    " WHERE id = :id AND organization_id = :org"
)


async def lock_state(
    session: AsyncSession, organization_id: UUID, import_id: UUID
) -> ImportState | None:
    """The state of the import, its row locked until the end of the transaction; `None` if the
    organisation has no such import."""
    found = await session.execute(_LOCK, {"id": import_id, "org": organization_id})
    value = found.scalar_one_or_none()
    return None if value is None else ImportState(value)


async def insert_preview(
    session: AsyncSession,
    organization_id: UUID,
    import_id: UUID,
    *,
    index: int,
    rendition_file_id: UUID,
    preview_file_id: UUID,
) -> None:
    await session.execute(
        _PREVIEW,
        {
            "import": import_id,
            "org": organization_id,
            "index": index,
            "rendition": rendition_file_id,
            "preview": preview_file_id,
        },
    )


async def mark_converted(
    session: AsyncSession,
    organization_id: UUID,
    import_id: UUID,
    *,
    rendition_file_id: UUID,
    engine: str,
    page_count: int,
) -> None:
    await session.execute(
        _CONVERTED,
        {
            "id": import_id,
            "org": organization_id,
            "rendition": rendition_file_id,
            "engine": engine,
            "pages": page_count,
        },
    )


async def mark_failed(
    session: AsyncSession, organization_id: UUID, import_id: UUID, *, code: str
) -> None:
    await session.execute(_FAILED, {"id": import_id, "org": organization_id, "code": code})
