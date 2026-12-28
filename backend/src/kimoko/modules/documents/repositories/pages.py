"""`app.page` (DATABASE_DESIGN.md §8). The only code that knows the table (with the counts of
`documents.py`).

Every read applies `document.read` **and** `draft_visibility` in the statement itself (INV-4, R1).
The position of a draft given out is its rank among the drafts the caller sees: the raw value would
count the hidden ones.

Reorder (DB-10, H-07): `uq_page_document_draft_position` is not deferrable, so the pages that move
first take the negative of their position, then their new one, in the same transaction. The service
holds the lock of the document, which serialises appends, deletes and reorders.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, case, func, or_, select, text
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.core.tenancy import TenantContext
from kimoko.modules.documents.domain.pages import PageDate
from kimoko.modules.documents.domain.timeline import Period, TimelinePosition
from kimoko.modules.documents.policies import draft_visibility
from kimoko.modules.documents.repositories.tables import document, page, page_errata

__all__ = [
    "PageRecord",
    "archived_ids",
    "delete",
    "draft_ids",
    "draft_positions",
    "errata_of",
    "insert",
    "lock_next_number",
    "mark_archived",
    "next_number",
    "number_of",
    "numbers_of",
    "read",
    "read_many",
    "read_timeline",
    "seal_counts",
    "set_positions",
    "update",
    "visible_ids",
]


@dataclass(frozen=True, slots=True)
class PageRecord:
    id: UUID
    document_id: UUID
    state: str
    number: int | None
    draft_position: int | None  # rank among the visible drafts
    title: str
    section_label: str | None
    page_date_start: date | None
    page_date_end: date | None
    date_precision: str
    author_label: str | None
    unsourced_accepted: bool
    corrects_page_id: UUID | None
    created_by: UUID
    created_at: datetime
    updated_at: datetime


def _rank(context: TenantContext) -> ColumnElement[int]:
    others = page.alias("other_draft")
    return (
        select(func.count())
        .select_from(others)
        .where(
            others.c.document_id == page.c.document_id,
            others.c.state == "draft",
            others.c.draft_position <= page.c.draft_position,
            draft_visibility(context, others),
        )
        .correlate(page, document)
        .scalar_subquery()
    )


def _visible(policy: AccessPolicy, organization_id: UUID, rank: ColumnElement[int]) -> Select[Any]:
    columns = (
        page.c.id,
        page.c.document_id,
        page.c.state,
        page.c.number,
        case((page.c.state == "draft", rank), else_=None),
        page.c.title,
        page.c.section_label,
        page.c.page_date_start,
        page.c.page_date_end,
        page.c.date_precision,
        page.c.author_label,
        page.c.unsourced_accepted,
        page.c.corrects_page_id,
        page.c.created_by,
        page.c.created_at,
        page.c.updated_at,
    )
    same_document = and_(
        page.c.document_id == document.c.id,
        page.c.organization_id == document.c.organization_id,
    )
    query = (
        select(*columns)
        .select_from(page.join(document, same_document))
        .where(
            page.c.organization_id == organization_id,
            or_(page.c.state != "draft", draft_visibility(policy.context, page)),
        )
    )
    return policy.filter_query(Permission.DOCUMENT_READ, query)


async def read(
    session: AsyncSession,
    policy: AccessPolicy,
    organization_id: UUID,
    page_id: UUID,
    *,
    lock: bool = False,
) -> PageRecord | None:
    """The page if the caller may see it, else `None` (absent and hidden look alike)."""
    query = _visible(policy, organization_id, _rank(policy.context)).where(page.c.id == page_id)
    if lock:
        query = query.with_for_update(of=page)
    row = (await session.execute(query)).first()
    return None if row is None else PageRecord(*row)


async def numbers_of(
    session: AsyncSession,
    policy: AccessPolicy,
    organization_id: UUID,
    page_ids: Sequence[UUID],
) -> dict[UUID, tuple[UUID, int]]:
    """(document, number) of the archived pages among `page_ids` the caller may read (SEC-03)."""
    if not page_ids:
        return {}
    query = _visible(policy, organization_id, _rank(policy.context)).where(
        page.c.id.in_(list(page_ids)), page.c.state == "archived"
    )
    rows = (await session.execute(query)).all()
    return {row.id: (row.document_id, row.number) for row in rows}


def visible_ids(policy: AccessPolicy, organization_id: UUID) -> Select[Any]:
    """Ids of the pages whose content the caller reads: not the withdrawn ones (H-02)."""
    query = _visible(policy, organization_id, _rank(policy.context)).where(
        page.c.state != "withdrawn"
    )
    return query.with_only_columns(page.c.id, maintain_column_froms=True)


async def read_many(
    session: AsyncSession,
    policy: AccessPolicy,
    organization_id: UUID,
    document_id: UUID,
    *,
    state: str | None = None,
    after: tuple[int, int] | None = None,
    limit: int | None = None,
) -> list[PageRecord]:
    """Archived and withdrawn pages by number, then the visible drafts by position.

    `after` is `(group, key)` of the last page given: group 0 and its number, or 1 and its rank.
    """
    rank = _rank(policy.context)
    group = case((page.c.state == "draft", 1), else_=0)
    key = case((page.c.state == "draft", rank), else_=page.c.number)
    query = _visible(policy, organization_id, rank).where(page.c.document_id == document_id)
    if state is not None:
        query = query.where(page.c.state == state)
    if after is not None:
        query = query.where(or_(group > after[0], and_(group == after[0], key > after[1])))
    query = query.order_by(group, key)
    if limit is not None:
        query = query.limit(limit)
    return [PageRecord(*row) for row in (await session.execute(query)).all()]


async def read_timeline(
    session: AsyncSession,
    policy: AccessPolicy,
    organization_id: UUID,
    document_id: UUID,
    *,
    period: Period,
    after: TimelinePosition | None,
    limit: int,
) -> list[PageRecord]:
    """The archived pages of a document, dated by start then number, then undated by number
    (E8.3). A bounded `period` keeps the dated pages whose period overlaps it.

    Rights apply in the statement (`_visible`, INV-4); withdrawn pages stay out until E12 (H-02).
    """
    start, number = page.c.page_date_start, page.c.number
    query = _visible(policy, organization_id, _rank(policy.context)).where(
        page.c.document_id == document_id, page.c.state == "archived"
    )
    if period.bounded:
        query = query.where(start.is_not(None))
    if period.start is not None:
        query = query.where(func.coalesce(page.c.page_date_end, start) >= period.start)
    if period.end is not None:
        query = query.where(start <= period.end)
    if after is not None and after.start is not None:
        query = query.where(
            or_(
                start > after.start,
                and_(start == after.start, number > after.number),
                start.is_(None),
            )
        )
    elif after is not None:
        query = query.where(start.is_(None), number > after.number)
    query = query.order_by(start.asc().nulls_last(), number).limit(limit)
    return [PageRecord(*row) for row in (await session.execute(query)).all()]


async def seal_columns(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> tuple[int, str, UUID] | None:
    """(number, sealed_hash, archival file) of an archived page. The caller checked the rights."""
    row = (
        await session.execute(
            text(
                "SELECT number, sealed_hash, archival_file_id FROM app.page"
                " WHERE id = :page AND organization_id = :org AND state = 'archived'"
            ),
            {"page": page_id, "org": organization_id},
        )
    ).one_or_none()
    return None if row is None else (row.number, row.sealed_hash, row.archival_file_id)


async def archived_ids(
    session: AsyncSession,
    organization_id: UUID,
    *,
    document_id: UUID | None,
    page_id: UUID | None,
    after: UUID | None,
    limit: int,
) -> list[UUID]:
    """Identifiers of the archived pages of an organisation, in order, after `after`. For a task
    that acts for the platform on every page (no right of its own: the caller is a command)."""
    rows = await session.execute(
        text(
            "SELECT id FROM app.page WHERE organization_id = :org AND state = 'archived'"
            " AND (CAST(:document AS uuid) IS NULL OR document_id = :document)"
            " AND (CAST(:page AS uuid) IS NULL OR id = :page)"
            " AND (CAST(:after AS uuid) IS NULL OR id > :after)"
            " ORDER BY id LIMIT :limit"
        ),
        {
            "org": organization_id,
            "document": document_id,
            "page": page_id,
            "after": after,
            "limit": limit,
        },
    )
    return [row.id for row in rows]


async def draft_ids(
    session: AsyncSession, policy: AccessPolicy, organization_id: UUID, document_id: UUID
) -> list[UUID]:
    """The drafts of the document the caller sees, in order (R1): what a refusal may name."""
    query = policy.filter_query(
        Permission.DOCUMENT_READ,
        select(page.c.id)
        .select_from(page.join(document, page.c.document_id == document.c.id))
        .where(
            page.c.organization_id == organization_id,
            page.c.document_id == document_id,
            page.c.state == "draft",
            draft_visibility(policy.context, page),
        )
        .order_by(page.c.draft_position),
    )
    return [row[0] for row in (await session.execute(query)).all()]


async def seal_counts(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> tuple[int, int]:
    """`(drafts, pages that were archived)` of a document the caller holds, hidden drafts
    included: the seal needs the whole truth, and the answer names nothing (INV-9)."""
    row = await session.execute(
        text(
            "SELECT count(*) FILTER (WHERE state = 'draft'),"
            " count(*) FILTER (WHERE state IN ('archived', 'withdrawn')) FROM app.page"
            " WHERE organization_id = :org AND document_id = :id"
        ),
        {"org": organization_id, "id": document_id},
    )
    drafts, archived = row.one()
    return int(drafts), int(archived)


async def draft_positions(
    session: AsyncSession, policy: AccessPolicy, organization_id: UUID, document_id: UUID
) -> dict[UUID, int]:
    """Raw positions of the visible drafts, for a reorder."""
    query = policy.filter_query(
        Permission.DOCUMENT_READ,
        select(page.c.id, page.c.draft_position)
        .select_from(page.join(document, page.c.document_id == document.c.id))
        .where(
            page.c.organization_id == organization_id,
            page.c.document_id == document_id,
            page.c.state == "draft",
            draft_visibility(policy.context, page),
        ),
    )
    return {row[0]: row[1] for row in (await session.execute(query)).all()}


async def insert(
    session: AsyncSession,
    *,
    page_id: UUID,
    organization_id: UUID,
    document_id: UUID,
    created_by: UUID,
    title: str,
    section_label: str | None,
    page_date: PageDate,
    author_label: str | None,
    unsourced_accepted: bool,
    corrects_page_id: UUID | None = None,
) -> None:
    """A draft at the end of the document (R7); the caller holds the lock of the document.
    `corrects_page_id` makes it an erratum (R3; `trg_page_erratum_target` checks DOM-03)."""
    await session.execute(
        text(
            "INSERT INTO app.page (id, organization_id, document_id, draft_position, title,"
            " section_label, page_date_start, page_date_end, date_precision, author_label,"
            " unsourced_accepted, corrects_page_id, created_by) VALUES (:id, :org, :document,"
            " (SELECT coalesce(max(draft_position), 0) + 1 FROM app.page"
            "   WHERE document_id = :document AND state = 'draft'),"
            " :title, :section, :start, :end, CAST(:precision AS app.date_precision), :author,"
            " :unsourced, :corrects, :creator)"
        ),
        {
            "id": page_id,
            "org": organization_id,
            "document": document_id,
            "title": title,
            "section": section_label,
            "start": page_date.start,
            "end": page_date.end,
            "precision": page_date.precision,
            "author": author_label,
            "unsourced": unsourced_accepted,
            "corrects": corrects_page_id,
            "creator": created_by,
        },
    )


async def update(
    session: AsyncSession, organization_id: UUID, page_id: UUID, changes: Mapping[str, Any]
) -> None:
    """`changes` maps column names (a fixed set, checked here) to new values."""
    allowed = {
        "title",
        "section_label",
        "author_label",
        "unsourced_accepted",
        "page_date_start",
        "page_date_end",
        "date_precision",
    }
    if not changes or not set(changes) <= allowed:
        raise ValueError("invalid page update")
    await session.execute(
        sql_update(page)
        .where(page.c.id == page_id, page.c.organization_id == organization_id)
        .values(**changes)
    )


async def delete(session: AsyncSession, organization_id: UUID, page_id: UUID) -> None:
    """A draft with its blocks and their links to sources (the sources stay)."""
    parameters = {"org": organization_id, "page": page_id}
    for statement in (
        "DELETE FROM app.block_source WHERE organization_id = :org AND block_id IN"
        " (SELECT id FROM app.block WHERE page_id = :page)",
        "DELETE FROM app.block WHERE organization_id = :org AND page_id = :page",
        "DELETE FROM app.page WHERE organization_id = :org AND id = :page AND state = 'draft'",
    ):
        await session.execute(text(statement), parameters)


async def next_number(session: AsyncSession, organization_id: UUID, document_id: UUID) -> int:
    """The number the next archived page would take (a withdrawn page keeps its number, H-02).
    Informative for a preview: archiving numbers under the lock of the document (INV-2)."""
    row = await session.execute(
        text(
            "SELECT coalesce(max(number), 0) + 1 FROM app.page"
            " WHERE organization_id = :org AND document_id = :document"
        ),
        {"org": organization_id, "document": document_id},
    )
    return int(row.scalar_one())


async def set_positions(
    session: AsyncSession, organization_id: UUID, positions: Mapping[UUID, int]
) -> None:
    await session.execute(
        text(
            "UPDATE app.page SET draft_position = -draft_position"
            " WHERE organization_id = :org AND id = ANY(:ids) AND state = 'draft'"
        ),
        {"org": organization_id, "ids": list(positions)},
    )
    await session.execute(
        text(
            "UPDATE app.page SET draft_position = :position"
            " WHERE organization_id = :org AND id = :id AND state = 'draft'"
        ),
        [{"org": organization_id, "id": i, "position": p} for i, p in positions.items()],
    )


async def number_of(session: AsyncSession, organization_id: UUID, page_id: UUID) -> int | None:
    """The number of an archived page of the organisation (the target of an erratum)."""
    row = await session.execute(
        text("SELECT number FROM app.page WHERE organization_id = :org AND id = :id"),
        {"org": organization_id, "id": page_id},
    )
    return row.scalar_one_or_none()


async def errata_of(session: AsyncSession, page_id: UUID) -> list[tuple[UUID, int]]:
    """The archived errata of a page, by number (`v_page_errata`: never a draft, INV-4, INV-9).

    The caller has read the page under `document.read`; an erratum belongs to the same document
    (DOM-03), so whoever reads the page may see its archived errata."""
    query = (
        select(page_errata.c.erratum_page_id, page_errata.c.erratum_number)
        .where(page_errata.c.page_id == page_id)
        .order_by(page_errata.c.erratum_number)
    )
    return [(row[0], int(row[1])) for row in await session.execute(query)]


async def lock_next_number(session: AsyncSession, organization_id: UUID, document_id: UUID) -> int:
    """Lock the document (serialises the archivings, INV-2) and read its counter."""
    row = await session.execute(
        text(
            "SELECT next_page_number FROM app.document"
            " WHERE organization_id = :org AND id = :id FOR UPDATE"
        ),
        {"org": organization_id, "id": document_id},
    )
    return int(row.scalar_one())


async def mark_archived(
    session: AsyncSession,
    organization_id: UUID,
    page_id: UUID,
    *,
    number: int,
    archived_by: UUID,
    archived_at: datetime,
    sealed_hash: str,
    archival_file_id: UUID,
) -> bool:
    """`draft -> archived` with `number` (DB-22: the counter of the document moves first, then
    the page takes `counter - 1`; the triggers check both). False if the page is not a draft."""
    await session.execute(
        text(
            "UPDATE app.document SET next_page_number = next_page_number + 1"
            " WHERE organization_id = :org"
            " AND id = (SELECT document_id FROM app.page WHERE id = :id AND organization_id = :org)"
        ),
        {"org": organization_id, "id": page_id},
    )
    done = await session.execute(
        text(
            "UPDATE app.page SET state = 'archived', number = :number, draft_position = NULL,"
            " sealed_hash = :sealed, archived_at = :at, archived_by = :by,"
            " archival_file_id = :file"
            " WHERE organization_id = :org AND id = :id AND state = 'draft'"
        ),
        {
            "org": organization_id,
            "id": page_id,
            "number": number,
            "sealed": sealed_hash,
            "at": archived_at,
            "by": archived_by,
            "file": archival_file_id,
        },
    )
    return bool(done.rowcount == 1)  # type: ignore[attr-defined]  # CursorResult


async def mark_withdrawn(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> UUID | None:
    """`archived -> withdrawn` (H-02): nothing else changes, the number stays reserved (INV-2;
    `trg_a_page_immutable`), and a request approved twice must exist (`trg_page_withdrawn_approved`;
    `executed_at` is written after). The document of the page, None if the page is not archived."""
    row = await session.execute(
        text(
            "UPDATE app.page SET state = 'withdrawn'"
            " WHERE organization_id = :org AND id = :id AND state = 'archived'"
            " RETURNING document_id"
        ),
        {"org": organization_id, "id": page_id},
    )
    document_id: UUID | None = row.scalar_one_or_none()
    return document_id
