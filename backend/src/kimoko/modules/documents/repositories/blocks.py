"""`app.block` (DATABASE_DESIGN.md §8). The only code that knows the table (with the delete of a
whole page in `pages.py`).

A block is only reached through its page, which the service reads first with the rights in the
query (INV-4); `visible_ids` is that condition for a search across pages. `position` given out is
the rank in the page (a delete leaves a gap).
"""

from __future__ import annotations

# ruff: noqa: S608 - constant SQL, every value is a bound parameter
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core.security.access import AccessPolicy
from kimoko.modules.documents.repositories import pages
from kimoko.modules.documents.repositories.tables import block

__all__ = [
    "NO_LIVE_SOURCE",
    "BlockRecord",
    "delete",
    "erase_texts_of_page",
    "insert",
    "page_of",
    "positions",
    "read_many",
    "set_file",
    "set_positions",
    "set_trust",
    "update",
    "visible_ids",
]


@dataclass(frozen=True, slots=True)
class BlockRecord:
    id: UUID
    page_id: UUID
    position: int
    type: str
    text_content: dict[str, Any] | None
    text_plain: str | None
    file_id: UUID | None
    caption: str | None
    language: str
    status: str
    origin: str
    validation_level: str
    validated_by: UUID | None
    validated_at: datetime | None
    sensitivity: str
    sacred_archive_requested: bool
    unsourced: bool


# Decision C of E12.4 (ADR 0090): a source that is a withdrawn page no longer counts, so a block
# left with no other source shows « Non sourcé » (INV-8); nothing is written. Shared by the reads
# of `documents` (here and `catalog`), for a block aliased `b`.
NO_LIVE_SOURCE = (
    "NOT EXISTS (SELECT 1 FROM app.block_source s JOIN app.source src ON src.id = s.source_id"
    " AND src.organization_id = s.organization_id"
    " LEFT JOIN app.page sp ON sp.id = src.archived_page_id"
    " AND sp.organization_id = src.organization_id"
    " WHERE s.block_id = b.id AND (sp.id IS NULL OR sp.state <> 'withdrawn'))"
)

_READ = text(
    "SELECT b.id, b.page_id, row_number() OVER (ORDER BY b.position), b.type::text,"
    " b.text_content, b.text_plain, b.file_id, b.caption, b.language, b.status::text,"
    " b.origin::text, b.validation_level::text, b.validated_by, b.validated_at,"
    " b.sensitivity::text, b.sacred_archive_requested,"
    " " + NO_LIVE_SOURCE + " FROM app.block b"
    " WHERE b.organization_id = :org AND b.page_id = :page ORDER BY b.position"
)
_PAGE_OF = text("SELECT page_id FROM app.block WHERE organization_id = :org AND id = :id")
_POSITIONS = text(
    "SELECT id, position FROM app.block WHERE organization_id = :org AND page_id = :page"
)
_INSERT = text(
    "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content,"
    " text_plain, file_id, caption, language, sensitivity, sacred_archive_requested)"
    " VALUES (:id, :org, :page,"
    " (SELECT coalesce(max(position), 0) + 1 FROM app.block WHERE page_id = :page),"
    " CAST(:type AS app.block_type), CAST(:content AS jsonb), :plain, :file, :caption,"
    " :language, CAST(:sensitivity AS app.sensitivity_level), :sacred)"
)
# Column -> its SQL assignment: the only columns an update may touch.
_ASSIGNMENTS = {
    "text_content": "text_content = CAST(:text_content AS jsonb)",
    "text_plain": "text_plain = :text_plain",
    "file_id": "file_id = :file_id",
    "caption": "caption = :caption",
    "language": "language = :language",
    "sensitivity": "sensitivity = CAST(:sensitivity AS app.sensitivity_level)",
    "sacred_archive_requested": "sacred_archive_requested = :sacred_archive_requested",
}


def visible_ids(policy: AccessPolicy, organization_id: UUID) -> Select[Any]:
    """Ids of the blocks the caller reads, to filter in the same statement (INV-4)."""
    return select(block.c.id).where(
        block.c.organization_id == organization_id,
        block.c.page_id.in_(pages.visible_ids(policy, organization_id)),
    )


async def read_many(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> list[BlockRecord]:
    rows = await session.execute(_READ, {"org": organization_id, "page": page_id})
    return [BlockRecord(*row) for row in rows.all()]


async def page_of(session: AsyncSession, organization_id: UUID, block_id: UUID) -> UUID | None:
    params = {"org": organization_id, "id": block_id}
    found: UUID | None = (await session.execute(_PAGE_OF, params)).scalar_one_or_none()
    return found


async def positions(session: AsyncSession, organization_id: UUID, page_id: UUID) -> dict[UUID, int]:
    rows = await session.execute(_POSITIONS, {"org": organization_id, "page": page_id})
    return {row[0]: row[1] for row in rows.all()}


async def insert(
    session: AsyncSession,
    *,
    block_id: UUID,
    organization_id: UUID,
    page_id: UUID,
    block_type: str,
    text_content: object | None,
    text_plain: str | None,
    file_id: UUID | None,
    caption: str | None,
    language: str,
    sensitivity: str,
    sacred_archive_requested: bool,
) -> None:
    """At the end of the page; the caller holds the lock of the page."""
    await session.execute(
        _INSERT,
        {
            "id": block_id,
            "org": organization_id,
            "page": page_id,
            "type": block_type,
            "content": None if text_content is None else json.dumps(text_content),
            "plain": text_plain,
            "file": file_id,
            "caption": caption,
            "language": language,
            "sensitivity": sensitivity,
            "sacred": sacred_archive_requested,
        },
    )


async def update(
    session: AsyncSession, organization_id: UUID, block_id: UUID, changes: Mapping[str, Any]
) -> None:
    if not changes or not set(changes) <= set(_ASSIGNMENTS):
        raise ValueError("invalid block update")
    assignments = ", ".join(_ASSIGNMENTS[name] for name in changes)
    parameters = dict(changes) | {"org": organization_id, "id": block_id}
    if "text_content" in changes:
        parameters["text_content"] = json.dumps(changes["text_content"])
    # Fixed fragments of `_ASSIGNMENTS` only: no input enters the statement.
    statement = f"UPDATE app.block SET {assignments} WHERE organization_id = :org AND id = :id"
    await session.execute(text(statement), parameters)


_TRUST_ASSIGNMENTS = {
    "status": "status = CAST(:status AS app.content_status)",
    "validation_level": "validation_level = CAST(:validation_level AS app.validation_level)",
    "validated_by": "validated_by = :validated_by",
    "validated_at": "validated_at = :validated_at",
}


async def set_trust(
    session: AsyncSession, organization_id: UUID, block_id: UUID, changes: Mapping[str, Any]
) -> None:
    """Status and validation only, apart from the content: they evolve after archiving."""
    if not changes or not set(changes) <= set(_TRUST_ASSIGNMENTS):
        raise ValueError("invalid trust update")
    assignments = ", ".join(_TRUST_ASSIGNMENTS[name] for name in changes)
    # Fixed fragments of `_TRUST_ASSIGNMENTS` only: no input enters the statement.
    statement = f"UPDATE app.block SET {assignments} WHERE organization_id = :org AND id = :id"
    parameters = dict(changes) | {"org": organization_id, "id": block_id}
    await session.execute(text(statement), parameters)


async def set_file(
    session: AsyncSession, organization_id: UUID, page_id: UUID, block_id: UUID, file_id: UUID
) -> None:
    """Point a block of a draft at the archived copy of its file (E5.4b); the database requires
    the file to be clean and the page to be a draft."""
    await session.execute(
        text(
            "UPDATE app.block SET file_id = :file"
            " WHERE organization_id = :org AND page_id = :page AND id = :id"
        ),
        {"org": organization_id, "page": page_id, "id": block_id, "file": file_id},
    )


async def delete(session: AsyncSession, organization_id: UUID, block_id: UUID) -> None:
    """The block and its links to sources (the sources stay)."""
    parameters = {"org": organization_id, "id": block_id}
    for statement in (
        "DELETE FROM app.block_source WHERE organization_id = :org AND block_id = :id",
        "DELETE FROM app.block WHERE organization_id = :org AND id = :id",
    ):
        await session.execute(text(statement), parameters)


# Option 2 of ADR 0091: the empty document a text block keeps (`ck_block_text` refuses NULL).
_ERASED = """CAST('{"type": "doc", "content": []}' AS jsonb)"""
_ERASE_TEXTS = text(
    "UPDATE app.block SET text_plain = NULL, caption = NULL,"
    f" text_content = CASE WHEN type = 'text' THEN {_ERASED} END"
    " WHERE organization_id = :org AND page_id = :page"
    " AND (text_plain IS NOT NULL OR caption IS NOT NULL"
    f" OR (type = 'text' AND text_content <> {_ERASED}))"
    " RETURNING id"
)


async def erase_texts_of_page(session: AsyncSession, organization_id: UUID, page_id: UUID) -> int:
    """Empty the text typed into the blocks of a withdrawn page whose key is erased (E12.4c,
    option 2 of ADR 0091); the number of blocks emptied. `trg_a_block_immutable` refuses it for
    any other page; a block already emptied is left alone, so a second run changes nothing."""
    result = await session.execute(_ERASE_TEXTS, {"org": organization_id, "page": page_id})
    return len(result.all())


async def set_positions(
    session: AsyncSession, organization_id: UUID, new_positions: Mapping[UUID, int]
) -> None:
    """`uq_block_page_position` is deferred to the commit: places are swapped directly."""
    await session.execute(
        text("UPDATE app.block SET position = :position WHERE organization_id = :org AND id = :id"),
        [{"org": organization_id, "id": i, "position": p} for i, p in new_positions.items()],
    )
