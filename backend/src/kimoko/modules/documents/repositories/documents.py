"""`app.document` (DATABASE_DESIGN.md §8). The only code that knows the table.

Reads go through `AccessPolicy.filter_query` (INV-4): the rights condition is in the statement
that sorts, pages and counts. Writes name the organisation; RLS isolates it anyway (INV-5).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select, text
from sqlalchemy import update as sql_update
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy
from kimoko.core.security.permissions import Permission
from kimoko.core.tenancy import TenantContext
from kimoko.modules.documents.policies import draft_visibility
from kimoko.modules.documents.repositories.tables import document, page

__all__ = [
    "DocumentRecord",
    "DocumentRef",
    "PageCounts",
    "brief",
    "continuation_chain",
    "followers",
    "free_slug",
    "guest_ids",
    "has_invitation",
    "insert",
    "lock_continuations",
    "mark_sealed",
    "page_counts",
    "read",
    "read_many",
    "sealed_at",
    "state_of",
    "update",
]

_COLUMNS = (
    document.c.id,
    document.c.organization_id,
    document.c.slug,
    document.c.title,
    document.c.description,
    document.c.author_id,
    document.c.is_institutional,
    document.c.origin,
    document.c.state,
    document.c.internal_visibility,
    document.c.language,
    document.c.category,
    document.c.doc_type,
    document.c.continues_document_id,
    document.c.created_at,
    document.c.updated_at,
)


@dataclass(frozen=True, slots=True)
class DocumentRecord:
    id: UUID
    organization_id: UUID
    slug: str
    title: str
    description: str | None
    author_id: UUID
    is_institutional: bool
    origin: str
    state: str
    internal_visibility: str
    language: str
    category: str | None
    doc_type: str | None
    continues_document_id: UUID | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class DocumentRef:
    """What a document shows of its neighbour in a chain of continuations (E8.4)."""

    id: UUID
    slug: str
    title: str
    state: str


FOLLOWERS_LIMIT = 50  # a list, never a count (INV-9); a document has few continuations


@dataclass(frozen=True, slots=True)
class PageCounts:
    archived: int
    drafts: int  # only what the reader may see (R1); 0 for anyone else


def _record(row: Sequence[Any]) -> DocumentRecord:
    return DocumentRecord(*row)


async def insert(
    session: AsyncSession,
    *,
    document_id: UUID,
    organization_id: UUID,
    slug: str,
    title: str,
    description: str | None,
    author_id: UUID,
    is_institutional: bool,
    internal_visibility: str,
    language: str,
    category: str | None,
    doc_type: str | None,
    continues_document_id: UUID | None,
    origin: str = "direct",
) -> None:
    await session.execute(
        text(
            "INSERT INTO app.document (id, organization_id, slug, title, description, author_id,"
            " is_institutional, origin, internal_visibility, language, category, doc_type,"
            " continues_document_id, created_by) VALUES (:id, :org, :slug, :title, :description,"
            " :author, :institutional, :origin, :visibility, :language, :category, :doc_type,"
            " :continues, :author)"
        ),
        {
            "id": document_id,
            "org": organization_id,
            "slug": slug,
            "title": title,
            "description": description,
            "author": author_id,
            "institutional": is_institutional,
            "visibility": internal_visibility,
            "language": language,
            "category": category,
            "doc_type": doc_type,
            "continues": continues_document_id,
            "origin": origin,
        },
    )


async def free_slug(session: AsyncSession, organization_id: UUID, candidates: Sequence[str]) -> str:
    """The first of `candidates` no document of the organisation holds. A concurrent creation can
    still take it before the commit: the unique constraint then answers `SLUG_TAKEN`."""
    found = await session.execute(
        text("SELECT slug FROM app.document WHERE organization_id = :org AND slug = ANY(:slugs)"),
        {"org": organization_id, "slugs": list(candidates)},
    )
    taken = {row[0] for row in found}
    for candidate in candidates:
        if candidate not in taken:
            return candidate
    raise KimokoError(ErrorCode.SLUG_TAKEN)


async def brief(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> tuple[str, UUID] | None:
    """Title and author of a document, for the caller who already holds a right on something
    that points at it (an import): no rights rule of its own."""
    found = await session.execute(
        text("SELECT title, author_id FROM app.document WHERE id = :id AND organization_id = :org"),
        {"id": document_id, "org": organization_id},
    )
    row = found.one_or_none()
    return None if row is None else (row[0], row[1])


async def read(
    session: AsyncSession,
    policy: AccessPolicy,
    document_id: UUID,
    organization_id: UUID,
    *,
    lock: bool = False,
) -> DocumentRecord | None:
    """The document if the caller may read it, else `None` (absent and hidden look alike).

    `lock` holds the row until the end of the transaction: two edits with the same ETag cannot
    both pass the `If-Match` check (API-03).
    """
    query = policy.filter_query(
        Permission.DOCUMENT_READ,
        select(*_COLUMNS).where(
            document.c.id == document_id, document.c.organization_id == organization_id
        ),
    )
    if lock:
        query = query.with_for_update()
    row = (await session.execute(query)).first()
    return None if row is None else _record(row)


_REF_COLUMNS = (document.c.id, document.c.slug, document.c.title, document.c.state)


async def lock_continuations(session: AsyncSession, organization_id: UUID) -> None:
    """Serialises the writers of a continuation link in the organisation until the commit (same
    key as `check_document_continuation`, E8.4): two concurrent edits cannot close a loop."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"document_continuation:{organization_id}"},
    )


async def continuation_chain(
    session: AsyncSession, organization_id: UUID, start_id: UUID
) -> list[UUID]:
    """`start_id` and every document it continues in turn, whatever the reader's rights: the
    answer is only a yes or no to the caller (a cycle), never shown (E8.4)."""
    found = await session.execute(
        text(
            "WITH RECURSIVE chain(id) AS (SELECT CAST(:start AS uuid) UNION"
            " SELECT d.continues_document_id FROM app.document d JOIN chain c ON d.id = c.id"
            " WHERE d.organization_id = :org AND d.continues_document_id IS NOT NULL)"
            " SELECT id FROM chain"
        ),
        {"start": start_id, "org": organization_id},
    )
    return [row[0] for row in found]


async def read_ref(
    session: AsyncSession, policy: AccessPolicy, document_id: UUID, organization_id: UUID
) -> DocumentRef | None:
    """The neighbour if the caller may read it, else `None` (INV-4)."""
    query = policy.filter_query(
        Permission.DOCUMENT_READ,
        select(*_REF_COLUMNS).where(
            document.c.id == document_id, document.c.organization_id == organization_id
        ),
    )
    row = (await session.execute(query)).first()
    return None if row is None else DocumentRef(*row)


async def followers(
    session: AsyncSession, policy: AccessPolicy, document_id: UUID, organization_id: UUID
) -> list[DocumentRef]:
    """The documents that continue this one and that the caller may read: rights in the query,
    before sort and limit (INV-4)."""
    query = policy.filter_query(
        Permission.DOCUMENT_READ,
        select(*_REF_COLUMNS).where(
            document.c.continues_document_id == document_id,
            document.c.organization_id == organization_id,
        ),
    )
    query = query.order_by(document.c.created_at.asc(), document.c.id.asc()).limit(FOLLOWERS_LIMIT)
    return [DocumentRef(*row) for row in (await session.execute(query)).all()]


async def read_many(
    session: AsyncSession,
    policy: AccessPolicy,
    organization_id: UUID,
    *,
    author_id: UUID | None,
    state: str | None,
    title_contains: str | None,
    sort: str,
    after: tuple[Any, UUID] | None,
    limit: int,
) -> list[DocumentRecord]:
    query: Select[Any] = select(*_COLUMNS).where(document.c.organization_id == organization_id)
    if author_id is not None:
        query = query.where(document.c.author_id == author_id)
    if state is not None:
        query = query.where(document.c.state == state)
    if title_contains:
        escaped = title_contains.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        query = query.where(document.c.title.ilike(f"%{escaped}%", escape="\\"))
    query = policy.filter_query(Permission.DOCUMENT_READ, query)  # INV-4: before sort and limit
    key = {"updated": document.c.updated_at, "created": document.c.created_at}.get(sort)
    if key is not None:  # newest first
        if after is not None:
            query = query.where(
                or_(key < after[0], and_(key == after[0], document.c.id < after[1]))
            )
        query = query.order_by(key.desc(), document.c.id.desc())
    else:  # `title`, A to Z
        if after is not None:
            query = query.where(
                or_(
                    document.c.title > after[0],
                    and_(document.c.title == after[0], document.c.id > after[1]),
                )
            )
        query = query.order_by(document.c.title.asc(), document.c.id.asc())
    return [_record(row) for row in (await session.execute(query.limit(limit))).all()]


async def guest_ids(session: AsyncSession, document_id: UUID) -> frozenset[UUID]:
    rows = await session.execute(
        text(
            "SELECT user_id FROM app.document_member WHERE document_id = :id AND revoked_at IS NULL"
        ),
        {"id": document_id},
    )
    return frozenset(row[0] for row in rows)


async def page_counts(
    session: AsyncSession, context: TenantContext, document_id: UUID
) -> PageCounts:
    """Counted with the same rights as the reads (INV-4): only the drafts the context sees."""
    visible_draft = and_(page.c.state == "draft", draft_visibility(context, page))
    query = (
        select(func.count().filter(page.c.state != "draft"), func.count().filter(visible_draft))
        .select_from(page.join(document, page.c.document_id == document.c.id))
        .where(page.c.document_id == document_id)
    )
    row = (await session.execute(query)).one()
    return PageCounts(row[0], row[1])


async def state_of(session: AsyncSession, organization_id: UUID, document_id: UUID) -> str:
    """The state of a document the caller already holds (it follows its pages, R8)."""
    row = await session.execute(
        select(document.c.state).where(
            document.c.organization_id == organization_id, document.c.id == document_id
        )
    )
    return str(row.scalar_one())


async def mark_sealed(
    session: AsyncSession, organization_id: UUID, document_id: UUID, *, by: UUID, at: datetime
) -> None:
    """The document becomes `sealed` (R9, INV-10). The trigger `trg_a_document_sealed` refuses
    it while a draft remains or when no page was archived."""
    await session.execute(
        text(
            "UPDATE app.document SET state = 'sealed', sealed_at = :at, sealed_by = :by"
            " WHERE organization_id = :org AND id = :id"
        ),
        {"org": organization_id, "id": document_id, "at": at, "by": by},
    )


async def sealed_at(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> datetime | None:
    found = await session.execute(
        text("SELECT sealed_at FROM app.document WHERE organization_id = :org AND id = :id"),
        {"org": organization_id, "id": document_id},
    )
    return found.scalar_one_or_none()


async def has_invitation(session: AsyncSession, organization_id: UUID, user_id: UUID) -> bool:
    found = await session.execute(
        text(
            "SELECT 1 FROM app.document_member WHERE organization_id = :org AND user_id = :user"
            " AND revoked_at IS NULL LIMIT 1"
        ),
        {"org": organization_id, "user": user_id},
    )
    return found.first() is not None


async def update(
    session: AsyncSession, organization_id: UUID, document_id: UUID, changes: dict[str, Any]
) -> None:
    """`changes` maps column names (a fixed set, checked by the service) to new values."""
    allowed = {
        "slug",
        "title",
        "description",
        "category",
        "doc_type",
        "language",
        "internal_visibility",
        "continues_document_id",
    }
    if not changes or not set(changes) <= allowed:
        raise ValueError("invalid document update")
    await session.execute(
        sql_update(document)
        .where(document.c.id == document_id, document.c.organization_id == organization_id)
        .values(**changes)
    )


@dataclass(frozen=True, slots=True)
class GuestRecord:
    user_id: UUID
    invited_by: UUID
    invited_at: datetime


async def guests(
    session: AsyncSession, organization_id: UUID, document_id: UUID
) -> list[GuestRecord]:
    """Active guests, oldest invitation first. The caller checked the rights on the document."""
    rows = await session.execute(
        text(
            "SELECT user_id, invited_by, invited_at FROM app.document_member"
            " WHERE organization_id = :org AND document_id = :id AND revoked_at IS NULL"
            " ORDER BY invited_at, user_id"
        ),
        {"org": organization_id, "id": document_id},
    )
    return [GuestRecord(*row) for row in rows.all()]


async def invite(
    session: AsyncSession,
    organization_id: UUID,
    document_id: UUID,
    *,
    user_id: UUID,
    invited_by: UUID,
    invited_at: datetime,
) -> None:
    """A new invitation, or the renewal of a revoked one."""
    await session.execute(
        text(
            "INSERT INTO app.document_member (document_id, organization_id, user_id, role_code,"
            " invited_by, invited_at) VALUES (:id, :org, :user, 'guest_contributor', :by, :at)"
            " ON CONFLICT (document_id, user_id) DO UPDATE SET invited_by = excluded.invited_by,"
            " invited_at = excluded.invited_at, revoked_at = NULL"
        ),
        {
            "id": document_id,
            "org": organization_id,
            "user": user_id,
            "by": invited_by,
            "at": invited_at,
        },
    )


async def revoke_guest(
    session: AsyncSession,
    organization_id: UUID,
    document_id: UUID,
    user_id: UUID,
    revoked_at: datetime,
) -> bool:
    revoked = await session.execute(
        text(
            "UPDATE app.document_member SET revoked_at = :at WHERE organization_id = :org"
            " AND document_id = :id AND user_id = :user AND revoked_at IS NULL RETURNING 1"
        ),
        {"at": revoked_at, "org": organization_id, "id": document_id, "user": user_id},
    )
    return revoked.first() is not None
