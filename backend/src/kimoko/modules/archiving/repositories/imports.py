"""`app.imported_file` and `app.import_page_preview` (E7.2c, E7.3a; DATABASE_DESIGN.md §11,
ADR 0047). The only code of `archiving` that knows the two tables.

Reads of an import carry the rule of who sees it (its creator, or an archivist) in the statement
(INV-4); RLS isolates the organisations (INV-5)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.archiving.domain.imports import ACTIVE_STATES, ImportState

__all__ = [
    "ImportPreviewRecord",
    "ImportRecord",
    "archived_count",
    "file_ids",
    "has_active",
    "insert",
    "insert_preview",
    "list_previews",
    "lock_preview",
    "lock_state",
    "mark_accepted",
    "mark_accepting",
    "mark_converted",
    "mark_failed",
    "read",
    "set_created_page",
    "set_state",
    "update_preview",
]

_INSERT = text(
    "INSERT INTO app.imported_file (id, organization_id, document_id, original_file_id,"
    " original_format, created_by)"
    " VALUES (:id, :org, :document, :file, :format, :user)"
)
_SET_STATE = text(
    "UPDATE app.imported_file SET state = CAST(:state AS app.import_state)"
    " WHERE id = :id AND organization_id = :org"
)
_ACTIVE = text(
    "SELECT EXISTS (SELECT 1 FROM app.imported_file WHERE document_id = :document"
    " AND organization_id = :org AND state::text = ANY(:active))"
)
_READ = text(
    "SELECT id, document_id, state::text, original_file_id, original_format, rendition_file_id,"
    " conversion_engine, page_count, unsourced_accepted, error_code, created_at, created_by"
    " FROM app.imported_file WHERE id = :id AND organization_id = :org"
    " AND (created_by = :user OR :archivist)"
)
_ARCHIVED = text(
    "SELECT count(*) FROM app.import_page_preview"
    " WHERE imported_file_id = :id AND organization_id = :org AND created_page_id IS NOT NULL"
)
_PREVIEWS = text(
    "SELECT page_index, rendition_file_id, preview_file_id, title, page_date_start,"
    " page_date_end, date_precision::text, sensitivity::text, reviewed, created_page_id"
    " FROM app.import_page_preview WHERE imported_file_id = :id AND organization_id = :org"
    " ORDER BY page_index"
)
_FILES = text(
    "SELECT rendition_file_id FROM app.import_page_preview"
    " WHERE imported_file_id = :id AND organization_id = :org"
    " UNION SELECT preview_file_id FROM app.import_page_preview"
    " WHERE imported_file_id = :id AND organization_id = :org"
    " UNION SELECT rendition_file_id FROM app.imported_file"
    " WHERE id = :id AND organization_id = :org AND rendition_file_id IS NOT NULL"
)


@dataclass(frozen=True, slots=True)
class ImportRecord:
    id: UUID
    document_id: UUID
    state: ImportState
    original_file_id: UUID
    original_format: str
    rendition_file_id: UUID | None
    conversion_engine: str | None
    page_count: int | None
    unsourced_accepted: bool
    error_code: str | None
    created_at: datetime
    created_by: UUID


@dataclass(frozen=True, slots=True)
class ImportPreviewRecord:
    page_index: int
    rendition_file_id: UUID
    preview_file_id: UUID
    title: str | None
    date_start: date | None
    date_end: date | None
    date_precision: str
    sensitivity: str
    reviewed: bool
    created_page_id: UUID | None


async def insert(
    session: AsyncSession,
    organization_id: UUID,
    import_id: UUID,
    *,
    document_id: UUID,
    original_file_id: UUID,
    original_format: str,
    user_id: UUID,
) -> None:
    await session.execute(
        _INSERT,
        {
            "id": import_id,
            "org": organization_id,
            "document": document_id,
            "file": original_file_id,
            "format": original_format,
            "user": user_id,
        },
    )


async def set_state(
    session: AsyncSession, organization_id: UUID, import_id: UUID, state: ImportState
) -> None:
    """The trigger of the table refuses any transition the state machine does not know."""
    await session.execute(
        _SET_STATE, {"id": import_id, "org": organization_id, "state": state.value}
    )


async def has_active(session: AsyncSession, organization_id: UUID, document_id: UUID) -> bool:
    """R13: an import of the document that has not ended."""
    found = await session.execute(
        _ACTIVE,
        {
            "document": document_id,
            "org": organization_id,
            "active": sorted(state.value for state in ACTIVE_STATES),
        },
    )
    return bool(found.scalar_one())


async def read(
    session: AsyncSession,
    organization_id: UUID,
    import_id: UUID,
    *,
    user_id: UUID,
    archivist: bool,
) -> ImportRecord | None:
    """The import if the caller created it or is an archivist; else `None` (404)."""
    found = await session.execute(
        _READ, {"id": import_id, "org": organization_id, "user": user_id, "archivist": archivist}
    )
    row = found.one_or_none()
    if row is None:
        return None
    return ImportRecord(row[0], row[1], ImportState(row[2]), *row[3:])


async def archived_count(session: AsyncSession, organization_id: UUID, import_id: UUID) -> int:
    found = await session.execute(_ARCHIVED, {"id": import_id, "org": organization_id})
    return int(found.scalar_one())


async def list_previews(
    session: AsyncSession, organization_id: UUID, import_id: UUID
) -> list[ImportPreviewRecord]:
    found = await session.execute(_PREVIEWS, {"id": import_id, "org": organization_id})
    return [ImportPreviewRecord(*row) for row in found]


async def file_ids(session: AsyncSession, organization_id: UUID, import_id: UUID) -> set[UUID]:
    """Every converted file of the import: whole rendition, page renditions and thumbnails."""
    found = await session.execute(_FILES, {"id": import_id, "org": organization_id})
    return {row[0] for row in found}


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


_LOCK_PREVIEW = text(
    "SELECT page_index, rendition_file_id, preview_file_id, title, page_date_start,"
    " page_date_end, date_precision::text, sensitivity::text, reviewed, created_page_id"
    " FROM app.import_page_preview WHERE imported_file_id = :id AND organization_id = :org"
    " AND page_index = :index FOR UPDATE"
)
_UPDATE_PREVIEW = text(
    "UPDATE app.import_page_preview SET title = :title, page_date_start = :start,"
    " page_date_end = :end, date_precision = CAST(:precision AS app.date_precision),"
    " sensitivity = CAST(:sensitivity AS app.sensitivity_level), reviewed = :reviewed"
    " WHERE imported_file_id = :id AND organization_id = :org AND page_index = :index"
)


async def lock_preview(
    session: AsyncSession, organization_id: UUID, import_id: UUID, index: int
) -> ImportPreviewRecord | None:
    """One preview, its row locked until the end of the transaction (API-03)."""
    found = await session.execute(
        _LOCK_PREVIEW, {"id": import_id, "org": organization_id, "index": index}
    )
    row = found.one_or_none()
    return None if row is None else ImportPreviewRecord(*row)


async def update_preview(
    session: AsyncSession,
    organization_id: UUID,
    import_id: UUID,
    index: int,
    *,
    title: str | None,
    date_start: date | None,
    date_end: date | None,
    date_precision: str,
    sensitivity: str,
    reviewed: bool,
) -> None:
    """The trigger of the table refuses it outside `awaiting_review` (API-10)."""
    await session.execute(
        _UPDATE_PREVIEW,
        {
            "id": import_id,
            "org": organization_id,
            "index": index,
            "title": title,
            "start": date_start,
            "end": date_end,
            "precision": date_precision,
            "sensitivity": sensitivity,
            "reviewed": reviewed,
        },
    )


_ACCEPTING = text(
    "UPDATE app.imported_file SET state = 'accepting', unsourced_accepted = :unsourced"
    " WHERE id = :id AND organization_id = :org"
)
_ACCEPTED = text(
    "UPDATE app.imported_file SET state = 'accepted', accepted_by = :user, accepted_at = :at"
    " WHERE id = :id AND organization_id = :org"
)
_CREATED_PAGE = text(
    "UPDATE app.import_page_preview SET created_page_id = :page"
    " WHERE imported_file_id = :id AND organization_id = :org AND page_index = :index"
)


async def mark_accepting(
    session: AsyncSession, organization_id: UUID, import_id: UUID, *, unsourced_accepted: bool
) -> None:
    """`awaiting_review → accepting` (API-15); the trigger refuses any other starting state."""
    await session.execute(
        _ACCEPTING, {"id": import_id, "org": organization_id, "unsourced": unsourced_accepted}
    )


async def mark_accepted(
    session: AsyncSession, organization_id: UUID, import_id: UUID, *, user_id: UUID, at: datetime
) -> None:
    """`accepting → accepted`: the creator accepted, now that every page is archived."""
    await session.execute(
        _ACCEPTED, {"id": import_id, "org": organization_id, "user": user_id, "at": at}
    )


async def set_created_page(
    session: AsyncSession, organization_id: UUID, import_id: UUID, index: int, page_id: UUID
) -> None:
    """Written once, only while `accepting` (trigger): the resumption finds the page again."""
    await session.execute(
        _CREATED_PAGE, {"id": import_id, "org": organization_id, "index": index, "page": page_id}
    )
