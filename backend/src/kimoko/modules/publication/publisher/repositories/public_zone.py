"""Writes of the schema `pub` (DATABASE_DESIGN.md §16), in the caller's transaction.

Every write is idempotent (`INSERT … ON CONFLICT … DO UPDATE`): running it twice leaves the same
rows. `write_publication` makes `pub` hold exactly the given content of one publication: pages no
longer in it lose their blocks, search entry and row (children before parents, no cascade, ADR
0066); the blocks of a page are written again, with new ids. No RLS on `pub` (public data, ADR
0066). `add_page` writes one future page into an active publication and leaves the others (E11.7b,
ADR 0080); `remove_page` takes one page out of it (E12.3, ADR 0087); `write_notice` puts the notice
of a withdrawn page at its number (H-02, E12.4b2). The caller sets the clock
(`updated_at`, `datestamp`: `core.clock`, never `now()`).
"""

# ruff: noqa: S608 - constant SQL, every value is a bound parameter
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
from kimoko.modules.publication.publisher.assembly import PublicIds
from kimoko.modules.publication.publisher.rows import (
    PubBlock,
    PublicationContent,
    PubNotice,
    PubOaiRecord,
    PubOrganization,
    PubPage,
    PubPublication,
)

__all__ = [
    "PageLinks",
    "active_publication_by_slug",
    "active_publication_ids",
    "add_page",
    "mark_republished",
    "mark_unsourced",
    "page_id_by_number",
    "publication_is_active",
    "remove_page",
    "update_options",
    "withdraw_publication",
    "write_notice",
    "write_publication",
]

_UPSERT_ORGANIZATION: Final = text(
    "INSERT INTO pub.organization (id, slug, name, presentation)"
    " VALUES (:id, :slug, :name, CAST(:presentation AS jsonb))"
    " ON CONFLICT (id) DO UPDATE SET slug = EXCLUDED.slug, name = EXCLUDED.name,"
    " presentation = EXCLUDED.presentation"
)
_UPSERT_PUBLICATION: Final = text(
    "INSERT INTO pub.publication (id, organization_id, slug, title, description, category,"
    " doc_type, language, document_date_start, document_date_end, date_precision, published_at,"
    " expires_at, download_terms, license, public_page_count, is_active, updated_at)"
    " VALUES (:id, :organization_id, :slug, :title, :description, :category, :doc_type,"
    " :language, :document_date_start, :document_date_end, :date_precision, :published_at,"
    " :expires_at, :download_terms, :license, :public_page_count, true, :at)"
    " ON CONFLICT (id) DO UPDATE SET slug = EXCLUDED.slug, title = EXCLUDED.title,"
    " description = EXCLUDED.description, category = EXCLUDED.category,"
    " doc_type = EXCLUDED.doc_type, language = EXCLUDED.language,"
    " document_date_start = EXCLUDED.document_date_start,"
    " document_date_end = EXCLUDED.document_date_end, date_precision = EXCLUDED.date_precision,"
    " published_at = EXCLUDED.published_at, expires_at = EXCLUDED.expires_at,"
    " download_terms = EXCLUDED.download_terms, license = EXCLUDED.license,"
    " public_page_count = EXCLUDED.public_page_count, is_active = true,"
    " updated_at = EXCLUDED.updated_at"
)
# Pages of the publication that are not in the new content (`:keep`), children first.
_STALE_PAGES: Final = (
    "SELECT id FROM pub.page WHERE publication_id = :publication_id"
    " AND id <> ALL(CAST(:keep AS uuid[]))"
)
_DELETE_STALE: Final = (
    text(f"DELETE FROM pub.search_entry WHERE page_id IN ({_STALE_PAGES})"),
    text(f"DELETE FROM pub.block WHERE page_id IN ({_STALE_PAGES})"),
    text(f"DELETE FROM pub.page WHERE id IN ({_STALE_PAGES})"),
)
_UPSERT_PAGE: Final = text(
    "INSERT INTO pub.page (id, publication_id, number, title, page_date_start, page_date_end,"
    " date_precision, archived_at, citation, public_identifier, is_partial, public_copy_key,"
    " light_copy_key, thumbnail_key, word_positions_key, public_sha256, errata_page_number,"
    " corrects_page_number)"
    " VALUES (:id, :publication_id, :number, :title, :page_date_start, :page_date_end,"
    " :date_precision, :archived_at, :citation, :public_identifier, :is_partial,"
    " :public_copy_key, :light_copy_key, :thumbnail_key, :word_positions_key, :public_sha256,"
    " :errata_page_number, :corrects_page_number)"
    " ON CONFLICT (id) DO UPDATE SET number = EXCLUDED.number, title = EXCLUDED.title,"
    " page_date_start = EXCLUDED.page_date_start, page_date_end = EXCLUDED.page_date_end,"
    " date_precision = EXCLUDED.date_precision, archived_at = EXCLUDED.archived_at,"
    " citation = EXCLUDED.citation, public_identifier = EXCLUDED.public_identifier,"
    " is_partial = EXCLUDED.is_partial, public_copy_key = EXCLUDED.public_copy_key,"
    " light_copy_key = EXCLUDED.light_copy_key, thumbnail_key = EXCLUDED.thumbnail_key,"
    " word_positions_key = EXCLUDED.word_positions_key,"
    " public_sha256 = EXCLUDED.public_sha256,"
    " errata_page_number = EXCLUDED.errata_page_number,"
    " corrects_page_number = EXCLUDED.corrects_page_number"
)
_DELETE_PAGE_BLOCKS: Final = text("DELETE FROM pub.block WHERE page_id = :page_id")
_INSERT_BLOCK: Final = text(
    "INSERT INTO pub.block (id, page_id, position, type, text_html, media_key, caption,"
    " language, status, origin, validation_level, validated_by_name, validated_at,"
    " is_unsourced, sources, attribution_labels)"
    " VALUES (:id, :page_id, :position, :type, :text_html, :media_key, :caption, :language,"
    " :status, :origin, :validation_level, :validated_by_name, :validated_at, :is_unsourced,"
    " CAST(:sources AS jsonb), CAST(:attribution_labels AS jsonb))"
)
_UPSERT_SEARCH_ENTRY: Final = text(
    "INSERT INTO pub.search_entry (page_id, publication_id, organization_id, category,"
    " doc_type, page_date_start, title_cache, public_text)"
    " VALUES (:page_id, :publication_id, :organization_id, :category, :doc_type,"
    " :page_date_start, :title_cache, :public_text)"
    " ON CONFLICT (page_id) DO UPDATE SET publication_id = EXCLUDED.publication_id,"
    " organization_id = EXCLUDED.organization_id, category = EXCLUDED.category,"
    " doc_type = EXCLUDED.doc_type, page_date_start = EXCLUDED.page_date_start,"
    " title_cache = EXCLUDED.title_cache, public_text = EXCLUDED.public_text"
)
_UPSERT_OAI: Final = text(
    "INSERT INTO pub.oai_record (identifier, publication_id, set_spec, datestamp, is_deleted,"
    " metadata_dc)"
    " VALUES (:identifier, :publication_id, :set_spec, :at, false, CAST(:metadata_dc AS jsonb))"
    " ON CONFLICT (identifier) DO UPDATE SET publication_id = EXCLUDED.publication_id,"
    " set_spec = EXCLUDED.set_spec, datestamp = EXCLUDED.datestamp, is_deleted = false,"
    " metadata_dc = EXCLUDED.metadata_dc"
)
_WITHDRAW: Final = (
    text("DELETE FROM pub.search_entry WHERE publication_id = :publication_id"),
    text(
        "DELETE FROM pub.block WHERE page_id IN"
        " (SELECT id FROM pub.page WHERE publication_id = :publication_id)"
    ),
    text("DELETE FROM pub.page WHERE publication_id = :publication_id"),
    text(
        "UPDATE pub.publication SET is_active = false, public_page_count = 0, updated_at = :at"
        " WHERE id = :publication_id"
    ),
    text(
        "UPDATE pub.oai_record SET is_deleted = true, metadata_dc = NULL, datestamp = :at"
        " WHERE publication_id = :publication_id AND NOT is_deleted"
    ),
)
_ACTIVE_BY_SLUG: Final = text(
    "SELECT id FROM pub.publication WHERE organization_id = :organization_id AND slug = :slug"
    " AND is_active"
)
_PAGES_BY_NUMBER: Final = text(
    "SELECT number, id FROM pub.page WHERE publication_id = :publication_id"
)
_IS_ACTIVE: Final = text("SELECT is_active FROM pub.publication WHERE id = :publication_id")
_PAGE_BY_NUMBER: Final = text(
    "SELECT id FROM pub.page WHERE publication_id = :publication_id AND number = :number"
)
_SET_LINKS: Final = text(
    "UPDATE pub.page SET errata_page_number = COALESCE(:erratum, errata_page_number),"
    " corrects_page_number = COALESCE(:corrects, corrects_page_number)"
    " WHERE id = :page_id AND publication_id = :publication_id"
)
_RECOUNT: Final = text(
    "UPDATE pub.publication SET updated_at = :at, public_page_count ="
    " (SELECT count(*) FROM pub.page WHERE publication_id = :publication_id"
    " AND NOT is_withdrawn_notice)"
    " WHERE id = :publication_id"
)
_TOUCH_OAI: Final = text(
    "UPDATE pub.oai_record SET datestamp = :at"
    " WHERE publication_id = :publication_id AND NOT is_deleted"
)
_ACTIVE: Final = text(
    "SELECT id FROM pub.publication WHERE organization_id = :organization_id AND is_active"
    " ORDER BY id"
)


@dataclass(frozen=True, slots=True)
class PageLinks:
    """A published page linked to a page just added (ADR 0072, decision 8): its latest erratum
    is now `erratum`, or the page it corrects is now published as number `corrects`."""

    page_id: UUID
    erratum: int | None = None
    corrects: int | None = None


def _json(value: Mapping[str, object] | Sequence[Mapping[str, object]]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


async def write_publication(
    session: AsyncSession, content: PublicationContent, *, at: datetime
) -> None:
    publication = content.publication
    await _write_organization(session, content.organization)
    await session.execute(_UPSERT_PUBLICATION, _publication_params(publication, at))
    keep = [page.id for page in content.pages]
    for statement in _DELETE_STALE:
        await session.execute(statement, {"publication_id": publication.id, "keep": keep})
    for page in content.pages:
        await _write_page(session, publication, page)
    await _write_oai(session, publication.id, content.oai_record, at)


async def add_page(
    session: AsyncSession,
    publication: PubPublication,
    page: PubPage,
    *,
    links: Sequence[PageLinks],
    at: datetime,
) -> None:
    """One future page into its active publication (R15, H-03): the page, its blocks and search
    entry, the erratum links of the published pages it touches, the page count recounted,
    `updated_at` and the OAI datestamp moved on. Nothing else of the other pages changes.
    Idempotent."""
    await _write_page(session, publication, page)
    for link in links:
        await session.execute(
            _SET_LINKS,
            {
                "page_id": link.page_id,
                "publication_id": publication.id,
                "erratum": link.erratum,
                "corrects": link.corrects,
            },
        )
    params = {"publication_id": publication.id, "at": at}
    await session.execute(_RECOUNT, params)
    await session.execute(_TOUCH_OAI, params)


_TOUCH_PUBLICATION: Final = text(
    "UPDATE pub.publication SET updated_at = :at WHERE id = :publication_id AND is_active"
)


async def mark_republished(session: AsyncSession, publication_id: UUID, *, at: datetime) -> None:
    """A copy made again after a suspension (E12.1b): `updated_at` and the OAI datestamp moved to
    `at`, so an incremental harvest that saw the deletion sees the record come back."""
    params = {"publication_id": publication_id, "at": at}
    await session.execute(_TOUCH_PUBLICATION, params)
    await session.execute(_TOUCH_OAI, params)


# One page out of its publication (E12.3): children first; the erratum links to its number
# follow the rule of the assembly (ADR 0072, decision 8: both pages in the publication, the
# latest erratum still there), so `publisher rebuild` makes the same rows.
_REMOVE_PAGE: Final = (
    text("DELETE FROM pub.search_entry WHERE page_id = :page_id"),
    text("DELETE FROM pub.block WHERE page_id = :page_id"),
    text("DELETE FROM pub.page WHERE id = :page_id AND publication_id = :publication_id"),
    text(
        "UPDATE pub.page SET corrects_page_number = NULL"
        " WHERE publication_id = :publication_id AND corrects_page_number = :number"
    ),
    text(
        "UPDATE pub.page p SET errata_page_number = (SELECT max(e.number) FROM pub.page e"
        " WHERE e.publication_id = :publication_id AND e.corrects_page_number = p.number)"
        " WHERE p.publication_id = :publication_id AND p.errata_page_number = :number"
    ),
)


async def remove_page(
    session: AsyncSession, publication_id: UUID, page_id: UUID, number: int, *, at: datetime
) -> None:
    """One page of an active publication removed (a revoked consent, E12.3): its search entry,
    blocks and row go, no notice takes its number, the erratum links to it follow, the page
    count is recounted, `updated_at` and the OAI datestamp move on. Idempotent."""
    params = {"publication_id": publication_id, "page_id": page_id, "number": number, "at": at}
    for statement in _REMOVE_PAGE:
        await session.execute(statement, params)
    await session.execute(_RECOUNT, params)
    await session.execute(_TOUCH_OAI, params)


# The notice of a withdrawn page (H-02, E12.4b2): the row keeps its id and number, loses its
# content; the erratum links to its number follow the rule of the removal (a notice corrects
# nothing and is no erratum), so `publisher rebuild` makes the same rows.
_UPSERT_NOTICE: Final = text(
    "INSERT INTO pub.page (id, publication_id, number, archived_at, citation, public_identifier,"
    " is_partial, is_withdrawn_notice, withdrawn_notice)"
    " VALUES (:page_id, :publication_id, :number, :archived_at, :citation, :public_identifier,"
    " false, true, :notice)"
    " ON CONFLICT (id) DO UPDATE SET number = EXCLUDED.number, title = NULL,"
    " page_date_start = NULL, page_date_end = NULL, date_precision = NULL,"
    " archived_at = EXCLUDED.archived_at, citation = EXCLUDED.citation,"
    " public_identifier = EXCLUDED.public_identifier, is_partial = false,"
    " is_withdrawn_notice = true, withdrawn_notice = EXCLUDED.withdrawn_notice,"
    " public_copy_key = NULL, light_copy_key = NULL, thumbnail_key = NULL,"
    " word_positions_key = NULL, public_sha256 = NULL, errata_page_number = NULL,"
    " corrects_page_number = NULL"
)


async def write_notice(
    session: AsyncSession, publication_id: UUID, notice: PubNotice, *, at: datetime
) -> None:
    """The page of that id becomes the notice of its withdrawal: its search entry and blocks go,
    the erratum links follow, the page count (notices excluded) is recounted, `updated_at` and
    the OAI datestamp move to `at`. Idempotent."""
    params = {"publication_id": publication_id, "page_id": notice.id, "number": notice.number}
    for statement in _REMOVE_PAGE[:2]:
        await session.execute(statement, params)
    await session.execute(
        _UPSERT_NOTICE,
        params
        | {
            "archived_at": notice.archived_at,
            "citation": notice.citation,
            "public_identifier": notice.public_identifier,
            "notice": notice.notice,
        },
    )
    for statement in _REMOVE_PAGE[3:]:
        await session.execute(statement, params)
    await session.execute(_RECOUNT, params | {"at": at})
    await session.execute(_TOUCH_OAI, params | {"at": at})


_MARK_UNSOURCED: Final = text(
    "UPDATE pub.block SET is_unsourced = true"
    " WHERE page_id = :page_id AND position = :position AND NOT is_unsourced"
)


async def mark_unsourced(session: AsyncSession, page_id: UUID, position: int) -> bool:
    """The block at that position of the `pub` page now shows « Non sourcé » (INV-8, decision C
    of E12.4: its only source was a withdrawn page). False when nothing changed."""
    result = await session.execute(_MARK_UNSOURCED, {"page_id": page_id, "position": position})
    return bool(result.rowcount)  # type: ignore[attr-defined]  # CursorResult


_UPDATE_OPTIONS: Final = text(
    "UPDATE pub.publication SET expires_at = :expires, download_terms = :terms, updated_at = :at"
    " WHERE id = :publication_id AND is_active"
)


async def update_options(
    session: AsyncSession,
    publication_id: UUID,
    *,
    expires_at: datetime | None,
    download_terms: str,
    at: datetime,
) -> bool:
    """The options changed in the private zone (E12.1c2): only the row of the publication, its
    files are unchanged (`download_terms` is applied when a file is served). False when the copy
    is not active. `updated_at` moves; the OAI-PMH date does not, its metadata (the licence)
    being the same (an ended copy is dated at read time, API_SPECIFICATION §OAI)."""
    params = {
        "publication_id": publication_id,
        "expires": expires_at,
        "terms": download_terms,
        "at": at,
    }
    result = await session.execute(_UPDATE_OPTIONS, params)
    return bool(result.rowcount)  # type: ignore[attr-defined]  # CursorResult


async def publication_is_active(session: AsyncSession, publication_id: UUID) -> bool:
    found = (
        await session.execute(_IS_ACTIVE, {"publication_id": publication_id})
    ).scalar_one_or_none()
    return found is True


async def page_id_by_number(
    session: AsyncSession, publication_id: UUID, number: int
) -> UUID | None:
    """The `pub` page of that number: a replay after `pub` was written but the private
    transaction rolled back takes its id again (same keys, ADR 0072 decision 1)."""
    params = {"publication_id": publication_id, "number": number}
    found: UUID | None = (await session.execute(_PAGE_BY_NUMBER, params)).scalar_one_or_none()
    return found


async def withdraw_publication(
    session: AsyncSession, publication_id: UUID, *, at: datetime
) -> None:
    """H-23 (DATABASE_DESIGN.md §16): the pages, blocks and search entries go, the publication
    stays inactive, its OAI record is marked deleted. Idempotent; a missing publication is no
    error."""
    for statement in _WITHDRAW:
        await session.execute(statement, {"publication_id": publication_id, "at": at})


async def active_publication_by_slug(
    session: AsyncSession, organization_id: UUID, slug: str
) -> PublicIds | None:
    """The active publication of this organisation and slug, with its page ids by number: a
    replay after `pub` was written but the private transaction rolled back takes them again
    (ADR 0072, decision 1). At most one (`uq_pub_publication_active_slug`)."""
    params = {"organization_id": organization_id, "slug": slug}
    publication_id = (await session.execute(_ACTIVE_BY_SLUG, params)).scalar_one_or_none()
    if publication_id is None:
        return None
    rows = await session.execute(_PAGES_BY_NUMBER, {"publication_id": publication_id})
    return PublicIds(publication_id, {row[0]: row[1] for row in rows.all()})


async def active_publication_ids(session: AsyncSession, organization_id: UUID) -> list[UUID]:
    rows = await session.execute(_ACTIVE, {"organization_id": organization_id})
    return [row[0] for row in rows]


async def _write_organization(session: AsyncSession, organization: PubOrganization) -> None:
    await session.execute(
        _UPSERT_ORGANIZATION,
        {
            "id": organization.id,
            "slug": organization.slug,
            "name": organization.name,
            "presentation": _json(organization.presentation),
        },
    )


def _publication_params(publication: PubPublication, at: datetime) -> dict[str, object]:
    return {
        "id": publication.id,
        "organization_id": publication.organization_id,
        "slug": publication.slug,
        "title": publication.title,
        "description": publication.description,
        "category": publication.category,
        "doc_type": publication.doc_type,
        "language": publication.language,
        "document_date_start": publication.document_date_start,
        "document_date_end": publication.document_date_end,
        "date_precision": publication.date_precision,
        "published_at": publication.published_at,
        "expires_at": publication.expires_at,
        "download_terms": publication.download_terms,
        "license": publication.license,
        "public_page_count": publication.public_page_count,
        "at": at,
    }


async def _write_page(session: AsyncSession, publication: PubPublication, page: PubPage) -> None:
    await session.execute(
        _UPSERT_PAGE,
        {
            "id": page.id,
            "publication_id": publication.id,
            "number": page.number,
            "title": page.title,
            "page_date_start": page.page_date_start,
            "page_date_end": page.page_date_end,
            "date_precision": page.date_precision,
            "archived_at": page.archived_at,
            "citation": page.citation,
            "public_identifier": page.public_identifier,
            "is_partial": page.is_partial,
            "public_copy_key": page.public_copy_key,
            "light_copy_key": page.light_copy_key,
            "thumbnail_key": page.thumbnail_key,
            "word_positions_key": page.word_positions_key,
            "public_sha256": page.public_sha256,
            "errata_page_number": page.errata_page_number,
            "corrects_page_number": page.corrects_page_number,
        },
    )
    await session.execute(_DELETE_PAGE_BLOCKS, {"page_id": page.id})
    if page.blocks:
        await session.execute(
            _INSERT_BLOCK, [_block_params(page.id, block) for block in page.blocks]
        )
    await session.execute(
        _UPSERT_SEARCH_ENTRY,
        {
            "page_id": page.id,
            "publication_id": publication.id,
            "organization_id": publication.organization_id,
            "category": publication.category,
            "doc_type": publication.doc_type,
            "page_date_start": page.page_date_start,
            # The page title weighs most (A); a page without one is found by the publication's.
            "title_cache": page.title or publication.title,
            "public_text": page.public_text,
        },
    )


def _block_params(page_id: UUID, block: PubBlock) -> dict[str, object]:
    return {
        "id": ids.new_id(),  # a new UUIDv7, never the id of the private block
        "page_id": page_id,
        "position": block.position,
        "type": block.type,
        "text_html": block.text_html,
        "media_key": block.media_key,
        "caption": block.caption,
        "language": block.language,
        "status": block.status,
        "origin": block.origin,
        "validation_level": block.validation_level,
        "validated_by_name": block.validated_by_name,
        "validated_at": block.validated_at,
        "is_unsourced": block.is_unsourced,
        "sources": _json(block.sources),
        "attribution_labels": _json(block.attribution_labels),
    }


async def _write_oai(
    session: AsyncSession, publication_id: UUID, record: PubOaiRecord, at: datetime
) -> None:
    await session.execute(
        _UPSERT_OAI,
        {
            "identifier": record.identifier,
            "publication_id": publication_id,
            "set_spec": record.set_spec,
            "at": at,
            "metadata_dc": _json(record.metadata_dc),
        },
    )
