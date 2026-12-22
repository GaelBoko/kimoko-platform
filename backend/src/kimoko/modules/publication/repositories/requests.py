"""`app.publication_request` and `app.publication_scope_item` (DATABASE_DESIGN.md §12). The only
code of `publication` that knows the two tables.

Rights are decided by the service before (the document is read with them, INV-4); RLS isolates the
organisations (INV-5). The triggers of the database repeat the freeze of the scope (E10.2a)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import ids
from kimoko.modules.publication.domain.options import RequestOptions
from kimoko.modules.publication.domain.request_state import RequestState
from kimoko.modules.publication.domain.scope import ScopeItem, ScopeItemType

__all__ = [
    "RequestRecord",
    "insert",
    "insert_authorization",
    "list_scope",
    "read",
    "read_many",
    "replace_scope",
    "set_state",
    "update_options",
]


@dataclass(frozen=True, slots=True)
class RequestRecord:
    id: UUID
    organization_id: UUID
    document_id: UUID
    state: RequestState
    requested_by: UUID
    requested_at: datetime
    updated_at: datetime
    options: RequestOptions


_COLUMNS = (
    "id, organization_id, document_id, state::text, requested_by, requested_at, updated_at,"
    " public_title, public_description, license, download_terms, expires_at, include_future_pages"
)
_SELECT = (
    f"SELECT {_COLUMNS} FROM app.publication_request WHERE organization_id = :org AND id = :id"  # noqa: S608
)
_READ = text(_SELECT)
_READ_LOCKED = text(f"{_SELECT} FOR UPDATE")
_INSERT = text(
    "INSERT INTO app.publication_request (id, organization_id, document_id, state, requested_by,"
    " requested_at, updated_at, public_title, public_description, license, download_terms,"
    " expires_at, include_future_pages) VALUES (:id, :org, :document, 'draft', :by, :at, :at,"
    " :title, :description, :license, :terms, :expires, :future)"
)
_UPDATE_OPTIONS = text(
    "UPDATE app.publication_request SET public_title = :title, public_description = :description,"
    " license = :license, download_terms = :terms, expires_at = :expires,"
    " include_future_pages = :future, updated_at = :at WHERE organization_id = :org AND id = :id"
)
_SET_STATE = text(
    "UPDATE app.publication_request SET state = CAST(:state AS app.publication_request_state),"
    " updated_at = :at WHERE organization_id = :org AND id = :id"
)
_DELETE_SCOPE = text(
    "DELETE FROM app.publication_scope_item WHERE organization_id = :org AND request_id = :id"
)
_INSERT_ITEM = text(
    "INSERT INTO app.publication_scope_item (id, organization_id, request_id, item_type,"
    " document_id, page_id, block_id, excluded) VALUES (:id, :org, :request,"
    " CAST(:type AS app.scope_item_type), :document, :page, :block, :excluded)"
)
_LIST_SCOPE = text(
    "SELECT item_type::text, page_id, block_id, excluded FROM app.publication_scope_item"
    " WHERE organization_id = :org AND request_id = :id ORDER BY id"
)


def _record(row: tuple[object, ...]) -> RequestRecord:
    (
        rid,
        org,
        document,
        state,
        by,
        at,
        updated,
        title,
        description,
        licence,
        terms,
        expires,
        future,
    ) = row
    return RequestRecord(
        id=UUID(str(rid)),
        organization_id=UUID(str(org)),
        document_id=UUID(str(document)),
        state=RequestState(str(state)),
        requested_by=UUID(str(by)),
        requested_at=at,  # type: ignore[arg-type]
        updated_at=updated,  # type: ignore[arg-type]
        options=RequestOptions(
            public_title=str(title),
            public_description=None if description is None else str(description),
            license=None if licence is None else str(licence),
            download_terms=str(terms),
            expires_at=expires,  # type: ignore[arg-type]
            include_future_pages=bool(future),
        ),
    )


async def read(
    session: AsyncSession, organization_id: UUID, request_id: UUID, *, lock: bool = False
) -> RequestRecord | None:
    row = (
        await session.execute(
            _READ_LOCKED if lock else _READ, {"org": organization_id, "id": request_id}
        )
    ).one_or_none()
    return None if row is None else _record(tuple(row))


async def insert(
    session: AsyncSession,
    *,
    request_id: UUID,
    organization_id: UUID,
    document_id: UUID,
    requested_by: UUID,
    at: datetime,
    options: RequestOptions,
) -> None:
    await session.execute(
        _INSERT,
        {
            "id": request_id,
            "org": organization_id,
            "document": document_id,
            "by": requested_by,
            "at": at,
            "title": options.public_title,
            "description": options.public_description,
            "license": options.license,
            "terms": options.download_terms,
            "expires": options.expires_at,
            "future": options.include_future_pages,
        },
    )


async def update_options(
    session: AsyncSession,
    organization_id: UUID,
    request_id: UUID,
    options: RequestOptions,
    *,
    at: datetime,
) -> None:
    await session.execute(
        _UPDATE_OPTIONS,
        {
            "org": organization_id,
            "id": request_id,
            "at": at,
            "title": options.public_title,
            "description": options.public_description,
            "license": options.license,
            "terms": options.download_terms,
            "expires": options.expires_at,
            "future": options.include_future_pages,
        },
    )


async def set_state(
    session: AsyncSession,
    organization_id: UUID,
    request_id: UUID,
    state: RequestState,
    *,
    at: datetime,
) -> None:
    await session.execute(
        _SET_STATE, {"org": organization_id, "id": request_id, "state": state.value, "at": at}
    )


async def replace_scope(
    session: AsyncSession,
    organization_id: UUID,
    request_id: UUID,
    document_id: UUID,
    items: Sequence[ScopeItem],
) -> None:
    """The scope as a whole: a draft's scope is replaced, never patched (the database refuses it
    once the request left `draft`)."""
    await session.execute(_DELETE_SCOPE, {"org": organization_id, "id": request_id})
    for item in items:
        await session.execute(
            _INSERT_ITEM,
            {
                "id": ids.new_id(),
                "org": organization_id,
                "request": request_id,
                "type": item.item_type.value,
                "document": document_id if item.item_type is ScopeItemType.DOCUMENT else None,
                "page": item.page_id,
                "block": item.block_id,
                "excluded": item.excluded,
            },
        )


async def list_scope(
    session: AsyncSession, organization_id: UUID, request_id: UUID
) -> list[ScopeItem]:
    rows = await session.execute(_LIST_SCOPE, {"org": organization_id, "id": request_id})
    return [
        ScopeItem(ScopeItemType(kind), page_id=page, block_id=block, excluded=excluded)
        for kind, page, block, excluded in rows
    ]


_LIST_HEAD = (
    "SELECT r.id, r.organization_id, r.document_id, r.state::text, r.requested_by,"
    " r.requested_at, r.updated_at, r.public_title, r.public_description, r.license,"
    " r.download_terms, r.expires_at, r.include_future_pages FROM app.publication_request r"
    " JOIN app.document d ON d.organization_id = r.organization_id AND d.id = r.document_id"
    " WHERE r.organization_id = :org AND d.author_id = :user"  # R14: the author alone asks
)


async def read_many(
    session: AsyncSession,
    organization_id: UUID,
    author_id: UUID,
    *,
    document_id: UUID | None,
    state: RequestState | None,
    after: tuple[datetime, UUID] | None,
    limit: int,
) -> list[RequestRecord]:
    """The requests on the documents of `author_id`, newest first. The rights are the `WHERE`
    (INV-4): nothing is read, counted or paged before it."""
    clauses = ""
    params: dict[str, object] = {"org": organization_id, "user": author_id, "limit": limit}
    if document_id is not None:
        clauses += " AND r.document_id = :document"
        params["document"] = document_id
    if state is not None:
        clauses += " AND r.state = CAST(:state AS app.publication_request_state)"
        params["state"] = state.value
    if after is not None:
        clauses += " AND (r.requested_at, r.id) < (:after_at, :after_id)"
        params["after_at"], params["after_id"] = after
    query = text(f"{_LIST_HEAD}{clauses} ORDER BY r.requested_at DESC, r.id DESC LIMIT :limit")
    return [_record(tuple(row)) for row in (await session.execute(query, params)).all()]


_INSERT_AUTHORIZATION = text(
    "INSERT INTO app.publication_authorization (id, organization_id, request_id, authorized_by,"
    " authorized_role, authorized_at, declaration_version, declaration_accepted)"
    " VALUES (:id, :org, :request, :by, :role, :at, :version, true)"
)


async def insert_authorization(
    session: AsyncSession,
    *,
    organization_id: UUID,
    request_id: UUID,
    authorized_by: UUID,
    authorized_role: str,
    at: datetime,
    declaration_version: str,
) -> None:
    """The declaration an authoriser accepted, kept with who and in which capacity (R14)."""
    await session.execute(
        _INSERT_AUTHORIZATION,
        {
            "id": ids.new_id(),
            "org": organization_id,
            "request": request_id,
            "by": authorized_by,
            "role": authorized_role,
            "at": at,
            "version": declaration_version,
        },
    )
