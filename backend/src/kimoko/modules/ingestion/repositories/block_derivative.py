"""`app.block_derivative` (DATABASE_DESIGN.md §14, ADR 0043; E6.3a). The only code that knows it.

A derivative is added, never changed or deleted: a later engine adds a row, a reader takes the
latest of a kind (`created_at`). The one exception: `erase_of_page` deletes those of a page whose
key is erased (E12.4c, decision A, ADR 0091; `trg_block_derivative_erasure`).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["BlockDerivative", "erase_of_page", "insert", "latest_of_page", "run_exists"]

_RUN_EXISTS = text(
    "SELECT 1 FROM app.block_derivative WHERE block_id = :block AND organization_id = :org"
    " AND kind = :kind AND engine = :engine AND engine_version = :version"
)
_INSERT = text(
    "INSERT INTO app.block_derivative (id, organization_id, page_id, block_id, kind, file_id,"
    " source_sha256, engine, engine_version) VALUES (:id, :org, :page, :block, :kind, :file,"
    " :source, :engine, :version)"
)
_ERASE = text(
    "DELETE FROM app.block_derivative WHERE page_id = :page AND organization_id = :org"
    " RETURNING file_id"
)
_LATEST = text(
    "SELECT DISTINCT ON (block_id, kind) block_id, kind, file_id, engine, engine_version"
    " FROM app.block_derivative WHERE page_id = :page AND organization_id = :org"
    " ORDER BY block_id, kind, created_at DESC, id DESC"
)


@dataclass(frozen=True, slots=True)
class BlockDerivative:
    block_id: UUID
    kind: str
    file_id: UUID
    engine: str
    engine_version: str


async def run_exists(
    session: AsyncSession,
    organization_id: UUID,
    block_id: UUID,
    kind: str,
    engine: str,
    engine_version: str,
) -> bool:
    found = await session.execute(
        _RUN_EXISTS,
        {
            "block": block_id,
            "org": organization_id,
            "kind": kind,
            "engine": engine,
            "version": engine_version,
        },
    )
    return found.first() is not None


async def insert(
    session: AsyncSession,
    organization_id: UUID,
    *,
    derivative_id: UUID,
    page_id: UUID,
    block_id: UUID,
    kind: str,
    file_id: UUID,
    source_sha256: str,
    engine: str,
    engine_version: str,
) -> None:
    await session.execute(
        _INSERT,
        {
            "id": derivative_id,
            "org": organization_id,
            "page": page_id,
            "block": block_id,
            "kind": kind,
            "file": file_id,
            "source": source_sha256,
            "engine": engine,
            "version": engine_version,
        },
    )


async def latest_of_page(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> list[BlockDerivative]:
    rows = await session.execute(_LATEST, {"page": page_id, "org": organization_id})
    return [BlockDerivative(*row) for row in rows.all()]


async def erase_of_page(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> tuple[int, frozenset[UUID]]:
    """Every derivative of the page deleted: how many, and the files they named."""
    rows = (await session.execute(_ERASE, {"page": page_id, "org": organization_id})).all()
    return len(rows), frozenset(r.file_id for r in rows)
