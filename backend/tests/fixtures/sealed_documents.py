"""Seal a document by SQL, for the tests that need a sealed one (E8.1).

Since E8.1 the database refuses to seal a document that has a draft (`draft_pages_remain`) or no
archived page (`no_archived_page`, DOM-06). A test that only needs the sealed state gives the
document one archived page the way the archiving does (counter first, then the page), then seals.
"""

from __future__ import annotations

from uuid import UUID

import asyncpg

from kimoko.core.ids import new_id
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres

__all__ = ["seal_document_as_owner", "seal_document_sql"]


async def seal_document_sql(
    conn: asyncpg.Connection, org: UUID, document: UUID, user: UUID
) -> None:
    """The scope of `conn` is the organisation of `document`; it must hold no draft."""
    page, archive = new_id(), new_id()
    await conn.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, encryption) VALUES ($1, $2, 'archive', $3, 'archival_rendition',"
        " 'application/pdf', 3, repeat('d', 64), 'page_dek')",
        archive, org, f"{org}/seal-{archive}",
    )  # fmt: skip
    await conn.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, (SELECT coalesce(max(draft_position), 0) + 1 FROM app.page"
        " WHERE document_id = $3), $4)",
        page, org, document, user,
    )  # fmt: skip
    await conn.execute(
        "UPDATE app.document SET next_page_number = next_page_number + 1 WHERE id = $1", document
    )
    await conn.execute(
        "UPDATE app.page SET state = 'archived', draft_position = NULL,"
        " number = (SELECT next_page_number - 1 FROM app.document WHERE id = $2),"
        " sealed_hash = repeat('e', 64), archived_at = now(), archived_by = $3,"
        " archival_file_id = $4 WHERE id = $1",
        page, document, user, archive,
    )  # fmt: skip
    await conn.execute(
        "UPDATE app.document SET state = 'sealed', sealed_at = now(), sealed_by = $2 WHERE id = $1",
        document, user,
    )  # fmt: skip


async def seal_document_as_owner(pg: KimokoPostgres, org: UUID, document: UUID, user: UUID) -> None:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            await seal_document_sql(conn, org, document, user)
    finally:
        await conn.close()
