"""Private rows of a publication (DATABASE_DESIGN.md §12; E11.3b2, ADR 0072): `publication`,
`publication_page`, `public_representation` and the `PUBLISHED` entry of `publication_history`;
for a future page (E11.7b, ADR 0080), its rows and the `PAGE_ADDED` entry; at the end of a
publication (E12.1a, H-23), `deleted_at` of its files; for one page removed from its
publications (E12.3, ADR 0087), its `withdrawn_at`, `deleted_at` of its files and `PAGE_REMOVED`.

Run as `app_rw` in the publisher's `UnitOfWork` (the organisation of the request: RLS isolates,
INV-5). `trg_publication_page_number` refuses a page that is not archived, of another document or
under another number (R6); `publication_history` is append only (R17). The caller sets the clock
(`core.clock`, never `now()`); identifiers come from `core.ids`. No rights check: the publisher is
the system actor, called on a `ready` request it has locked (ADR 0072, decision 6).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import ids
from kimoko.modules.publication.publisher.assembly import (
    AssembledPage,
    AssembledPublication,
    PrivateIds,
)

__all__ = [
    "PAGE_REMOVED",
    "HeldPage",
    "active_slug_holder",
    "existing_publication",
    "held_page",
    "insert_page",
    "insert_page_removed",
    "insert_publication",
    "live_page_count",
    "lock_publisher",
    "mark_files_deleted",
    "mark_page_removed",
    "publications_holding",
    "request_of_publication",
]

PUBLISHED: Final = "PUBLISHED"
PAGE_ADDED: Final = "PAGE_ADDED"
PAGE_REMOVED: Final = "PAGE_REMOVED"

_EXISTING: Final = text(
    "SELECT id FROM app.publication WHERE organization_id = :org AND request_id = :request"
)
_EXISTING_PAGES: Final = text(
    "SELECT source_page_id, id FROM app.publication_page"
    " WHERE organization_id = :org AND publication_id = :publication"
)
# `uq_publication_active_slug`: the states that hold a public slug.
_SLUG_HOLDER: Final = text(
    "SELECT request_id FROM app.publication WHERE organization_id = :org AND public_slug = :slug"
    " AND state IN ('published', 'suspended')"
)
_REQUEST_OF: Final = text(
    "SELECT request_id FROM app.publication WHERE organization_id = :org AND id = :publication"
)
# The publisher lock of an organisation (ADR 0073): shared by each publication, exclusive for
# `publisher rebuild`. Transaction scoped: released at the commit or rollback.
_LOCK_SHARED: Final = text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:key, 0))")
_LOCK_EXCLUSIVE: Final = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
_INSERT_PUBLICATION: Final = text(
    "INSERT INTO app.publication (id, organization_id, request_id, document_id, public_slug,"
    " state, published_at, expires_at, download_terms)"
    " VALUES (:id, :org, :request, :document, :slug, 'published', :published_at, :expires_at,"
    " :terms)"
)
_INSERT_PAGE: Final = text(
    "INSERT INTO app.publication_page (id, organization_id, publication_id, source_page_id,"
    " public_number, included_block_ids, is_full_page, public_sha256, published_at)"
    " VALUES (:id, :org, :publication, :source, :number, CAST(:blocks AS uuid[]), :full,"
    " :sha256, :at)"
)
_INSERT_REPRESENTATION: Final = text(
    "INSERT INTO app.public_representation (id, organization_id, publication_page_id, kind,"
    " public_object_key, sha256, page_count, format, reused_archival_file,"
    " cleaning_policy_version, block_id)"
    " VALUES (:id, :org, :page, :kind, :key, :sha256, :page_count, :format, :reused,"
    " :cleaning, :block)"
)
# H-23: the records stay, marked deleted (no DELETE for `app_rw`).
_MARK_DELETED: Final = text(
    "UPDATE app.public_representation r SET deleted_at = :at FROM app.publication_page p"
    " WHERE p.id = r.publication_page_id AND p.organization_id = :org"
    " AND p.publication_id = :publication AND r.organization_id = :org AND r.deleted_at IS NULL"
)
# The publications still showing a page (E12.3): online or suspended, the page not removed yet.
_HOLDING: Final = text(
    "SELECT pp.publication_id FROM app.publication_page pp"
    " JOIN app.publication p ON p.id = pp.publication_id AND p.organization_id = pp.organization_id"
    " WHERE pp.organization_id = :org AND pp.source_page_id = :page AND pp.withdrawn_at IS NULL"
    " AND p.state IN ('published', 'suspended') ORDER BY pp.publication_id"
)
_HELD: Final = text(
    "SELECT id, public_number FROM app.publication_page WHERE organization_id = :org"
    " AND publication_id = :publication AND source_page_id = :page AND withdrawn_at IS NULL"
)
_WITHDRAW_PAGE: Final = text(
    "UPDATE app.publication_page SET withdrawn_at = :at"
    " WHERE organization_id = :org AND id = :id AND withdrawn_at IS NULL"
)
_MARK_PAGE_FILES: Final = text(
    "UPDATE app.public_representation SET deleted_at = :at"
    " WHERE organization_id = :org AND publication_page_id = :page AND deleted_at IS NULL"
)
_LIVE_PAGES: Final = text(
    "SELECT count(*) FROM app.publication_page"
    " WHERE organization_id = :org AND publication_id = :publication AND withdrawn_at IS NULL"
)
_INSERT_HISTORY: Final = text(
    "INSERT INTO app.publication_history (id, organization_id, request_id, publication_id,"
    " event, actor_id, occurred_at, details)"
    " VALUES (:id, :org, :request, :publication, :event, NULL, :at, CAST(:details AS jsonb))"
)


async def lock_publisher(session: AsyncSession, organization_id: UUID, *, exclusive: bool) -> None:
    """Waits for the publisher lock of the organisation, until the end of the transaction."""
    statement = _LOCK_EXCLUSIVE if exclusive else _LOCK_SHARED
    await session.execute(statement, {"key": f"kimoko.publisher:{organization_id}"})


async def existing_publication(
    session: AsyncSession, organization_id: UUID, request_id: UUID
) -> PrivateIds | None:
    """The publication already made for the request (`request_id` is unique) and its pages by
    source page: a replay takes their ids again (ADR 0072, decision 1)."""
    params = {"org": organization_id, "request": request_id}
    publication_id = (await session.execute(_EXISTING, params)).scalar_one_or_none()
    if publication_id is None:
        return None
    rows = await session.execute(
        _EXISTING_PAGES, {"org": organization_id, "publication": publication_id}
    )
    return PrivateIds(publication_id, {row[0]: row[1] for row in rows.all()})


async def active_slug_holder(
    session: AsyncSession, organization_id: UUID, slug: str
) -> UUID | None:
    """The request whose publication holds `slug` (published or suspended), if any: another
    request refuses the publication before anything is written (ADR 0072, decision 7)."""
    params = {"org": organization_id, "slug": slug}
    found: UUID | None = (await session.execute(_SLUG_HOLDER, params)).scalar_one_or_none()
    return found


async def request_of_publication(
    session: AsyncSession, organization_id: UUID, publication_id: UUID
) -> UUID | None:
    """The request of a private publication: the ids of a `pub` publication are taken again only
    when no other request owns them (a remainder of a rolled-back transaction, decision 1)."""
    params = {"org": organization_id, "publication": publication_id}
    found: UUID | None = (await session.execute(_REQUEST_OF, params)).scalar_one_or_none()
    return found


async def insert_publication(
    session: AsyncSession,
    *,
    organization_id: UUID,
    request_id: UUID,
    document_id: UUID,
    assembled: AssembledPublication,
    at: datetime,
) -> None:
    """The publication, its pages, their files and the `PUBLISHED` history entry, in the
    caller's transaction. The history holds counts only, never content (DB-17)."""
    org = organization_id
    publication_id = assembled.publication_id
    await session.execute(
        _INSERT_PUBLICATION,
        {
            "id": publication_id,
            "org": org,
            "request": request_id,
            "document": document_id,
            "slug": assembled.public_slug,
            "published_at": assembled.published_at,
            "expires_at": assembled.expires_at,
            "terms": assembled.download_terms,
        },
    )
    file_count = await _insert_pages(session, org, publication_id, assembled.pages, at)
    details = {
        "page_count": len(assembled.pages),
        "partial_page_count": sum(not page.is_full_page for page in assembled.pages),
        "file_count": file_count,
    }
    await _insert_history(session, org, request_id, publication_id, PUBLISHED, at, details)


async def insert_page(
    session: AsyncSession,
    *,
    organization_id: UUID,
    request_id: UUID,
    publication_id: UUID,
    page: AssembledPage,
    run_id: UUID,
    at: datetime,
) -> int:
    """A future page added to its publication (R15, H-03): its rows, its files and the
    `PAGE_ADDED` entry (identifiers and counts only, DB-17). The number of files."""
    org = organization_id
    file_count = await _insert_pages(session, org, publication_id, (page,), at)
    details = {
        "page_id": str(page.source_page_id),
        "run_id": str(run_id),
        "number": page.number,
        "is_full_page": page.is_full_page,
        "file_count": file_count,
    }
    await _insert_history(session, org, request_id, publication_id, PAGE_ADDED, at, details)
    return file_count


async def _insert_pages(
    session: AsyncSession,
    org: UUID,
    publication_id: UUID,
    assembled: Sequence[AssembledPage],
    at: datetime,
) -> int:
    pages = [
        {
            "id": page.publication_page_id,
            "org": org,
            "publication": publication_id,
            "source": page.source_page_id,
            "number": page.number,
            "blocks": list(page.included_block_ids),
            "full": page.is_full_page,
            "sha256": page.public_sha256,
            "at": at,
        }
        for page in assembled
    ]
    if pages:
        await session.execute(_INSERT_PAGE, pages)
    representations = [
        {
            "id": ids.new_id(),
            "org": org,
            "page": row.publication_page_id,
            "kind": row.kind.value,
            "key": row.public_object_key,
            "sha256": row.sha256,
            "page_count": row.page_count,
            "format": row.format,
            "reused": row.reused_archival_file,
            "cleaning": row.cleaning_policy_version,
            "block": row.block_id,
        }
        for page in assembled
        for row in page.representations
    ]
    if representations:
        await session.execute(_INSERT_REPRESENTATION, representations)
    return len(representations)


async def _insert_history(
    session: AsyncSession,
    org: UUID,
    request_id: UUID,
    publication_id: UUID,
    event: str,
    at: datetime,
    details: Mapping[str, object],
) -> None:
    await session.execute(
        _INSERT_HISTORY,
        {
            "id": ids.new_id(),
            "org": org,
            "request": request_id,
            "publication": publication_id,
            "event": event,
            "at": at,
            "details": json.dumps(details, sort_keys=True, separators=(",", ":")),
        },
    )


async def mark_files_deleted(
    session: AsyncSession, organization_id: UUID, publication_id: UUID, *, at: datetime
) -> int:
    """`deleted_at` on every file of the publication not marked yet; the number marked."""
    params = {"org": organization_id, "publication": publication_id, "at": at}
    result = await session.execute(_MARK_DELETED, params)
    return int(getattr(result, "rowcount", 0) or 0)


@dataclass(frozen=True, slots=True)
class HeldPage:
    """A page a publication still shows: `id` is also the id of its `pub.page` (ADR 0072)."""

    id: UUID
    number: int


async def publications_holding(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> list[UUID]:
    """The `published` or `suspended` publications whose copy still holds the source page. Not
    locked: each one is locked and read again by the caller."""
    rows = await session.execute(_HOLDING, {"org": organization_id, "page": page_id})
    return [UUID(str(row[0])) for row in rows]


async def held_page(
    session: AsyncSession, organization_id: UUID, publication_id: UUID, page_id: UUID
) -> HeldPage | None:
    """The row of the source page in the publication, None once removed (a replay)."""
    params = {"org": organization_id, "publication": publication_id, "page": page_id}
    row = (await session.execute(_HELD, params)).one_or_none()
    return None if row is None else HeldPage(UUID(str(row[0])), int(row[1]))


async def mark_page_removed(
    session: AsyncSession, organization_id: UUID, publication_page_id: UUID, *, at: datetime
) -> None:
    """`withdrawn_at` on the page of the publication and `deleted_at` on its files (H-23: the
    records stay, with their hashes)."""
    await session.execute(
        _WITHDRAW_PAGE, {"org": organization_id, "id": publication_page_id, "at": at}
    )
    await session.execute(
        _MARK_PAGE_FILES, {"org": organization_id, "page": publication_page_id, "at": at}
    )


async def live_page_count(
    session: AsyncSession, organization_id: UUID, publication_id: UUID
) -> int:
    """The pages the publication still shows (removed ones left out)."""
    params = {"org": organization_id, "publication": publication_id}
    return int((await session.execute(_LIVE_PAGES, params)).scalar_one())


async def insert_page_removed(
    session: AsyncSession,
    *,
    organization_id: UUID,
    request_id: UUID,
    publication_id: UUID,
    details: Mapping[str, object],
    at: datetime,
) -> None:
    """The `PAGE_REMOVED` entry of the history, by the system (identifiers only, DB-17)."""
    await _insert_history(
        session, organization_id, request_id, publication_id, PAGE_REMOVED, at, details
    )
