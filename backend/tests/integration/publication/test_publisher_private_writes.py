"""The private rows of a publication written by the publisher (E11.3b2; DATABASE_DESIGN §12;
ADR 0072).

As `app_rw`, through SQLAlchemy as the publisher's `UnitOfWork` does, in one transaction rolled back
at the end: `insert_publication` writes the publication, its pages, their files (`block_id` for the
media of a block) and one `PUBLISHED` history entry (system actor, counts only);
`existing_publication` reads the ids back for a replay; RLS hides them from another organisation
(INV-5); `trg_publication_page_number` (R6) and the unique request refuse what they must.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import asyncpg
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import db
from kimoko.core.ids import new_id
from kimoko.modules.publication.domain.copy_files import CLEANING_POLICY_VERSION, PublicFileKind
from kimoko.modules.publication.publisher.assembly import (
    AssembledPage,
    AssembledPublication,
    PrivateIds,
    RepresentationRow,
)
from kimoko.modules.publication.publisher.repositories.private_writes import (
    existing_publication,
    insert_publication,
)
from kimoko.modules.publication.publisher.rows import (
    PublicationContent,
    PubOaiRecord,
    PubOrganization,
    PubPublication,
)
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_B, USERS, row_id, seed_two_organizations, set_scope
from tests.invariants._archived import DOCUMENT_A, ORG_A, SEALED_A, USER_A

pytestmark = pytest.mark.docker

AT = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
EXPIRES = datetime(2027, 12, 31, tzinfo=UTC)
SLUG = "mouyondzi"  # the seeded publication of A is `fictive`
COPY_SHA = "a" * 64
THUMB_SHA = "b" * 64
MEDIA_SHA = "c" * 64
BLOCK_A = row_id("block", ORG_A)


@pytest.fixture
async def session(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[AsyncSession]:
    pg = kimoko_postgres_at_head
    engine = db.create_engine(
        f"postgresql://app_rw@{pg.host}:{pg.port}/kimoko_private",
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=1,
    )
    opened = db.session_factory(engine)()
    await opened.begin()
    await opened.execute(text("SELECT 1"))  # the transaction is open before the raw seeding
    try:
        raw = await _raw(opened)
        await seed_two_organizations(raw)
        await set_scope(raw, org=ORG_A, user=USER_A)
        yield opened
    finally:
        await opened.rollback()
        await opened.close()
        await engine.dispose()


async def _raw(session: AsyncSession) -> asyncpg.Connection:
    connection = await session.connection()
    raw = await connection.get_raw_connection()
    driver = raw.driver_connection
    assert isinstance(driver, asyncpg.Connection)
    return driver


async def _request(session: AsyncSession) -> UUID:
    request_id = new_id()
    await session.execute(
        text(
            "INSERT INTO app.publication_request (id, organization_id, document_id,"
            " requested_by, public_title) VALUES (:id, :org, :doc, :user, 'Mouyondzi')"
        ),
        {"id": request_id, "org": ORG_A, "doc": DOCUMENT_A, "user": USER_A},
    )
    return request_id


def _assembled(*, number: int = 1, partial: bool = False, slug: str = SLUG) -> AssembledPublication:
    publication_id, page_id = new_id(), new_id()
    representations = (
        RepresentationRow(
            publication_page_id=page_id,
            kind=PublicFileKind.PUBLIC_COPY,
            public_object_key=f"{ORG_A}/{publication_id}/{page_id}/public_copy/{COPY_SHA}.pdf",
            sha256=COPY_SHA,
            format="application/pdf",
            page_count=1,
            reused_archival_file=not partial,
            cleaning_policy_version=CLEANING_POLICY_VERSION,
            block_id=None,
        ),
        RepresentationRow(
            publication_page_id=page_id,
            kind=PublicFileKind.THUMBNAIL,
            public_object_key=f"{ORG_A}/{publication_id}/{page_id}/thumbnail/{THUMB_SHA}.webp",
            sha256=THUMB_SHA,
            format="image/webp",
            page_count=None,
            reused_archival_file=False,
            cleaning_policy_version=CLEANING_POLICY_VERSION,
            block_id=None,
        ),
        RepresentationRow(
            publication_page_id=page_id,
            kind=PublicFileKind.LIGHT_COPY,
            public_object_key=f"{ORG_A}/{publication_id}/{page_id}/light_copy/{MEDIA_SHA}.webp",
            sha256=MEDIA_SHA,
            format="image/webp",
            page_count=None,
            reused_archival_file=False,
            cleaning_policy_version=CLEANING_POLICY_VERSION,
            block_id=BLOCK_A,
        ),
    )
    page = AssembledPage(
        publication_page_id=page_id,
        source_page_id=SEALED_A,
        number=number,
        included_block_ids=(BLOCK_A,) if partial else (),
        public_sha256=COPY_SHA,
        representations=representations,
        uploads=(),
    )
    content = PublicationContent(
        organization=PubOrganization(id=ORG_A, slug="org-a", name="A"),
        publication=PubPublication(
            id=publication_id,
            organization_id=ORG_A,
            slug=SLUG,
            title="Mouyondzi",
            published_at=AT,
            download_terms="download_allowed",
            public_page_count=1,
        ),
        pages=(),
        oai_record=PubOaiRecord(
            identifier="oai:t:org-a/mouyondzi", set_spec="org-a", metadata_dc={}
        ),
    )
    return AssembledPublication(
        publication_id=publication_id,
        public_slug=slug,
        published_at=AT,
        expires_at=EXPIRES,
        download_terms="download_allowed",
        content=content,
        pages=(page,),
    )


async def _insert(session: AsyncSession, request_id: UUID, assembled: AssembledPublication) -> None:
    await insert_publication(
        session,
        organization_id=ORG_A,
        request_id=request_id,
        document_id=DOCUMENT_A,
        assembled=assembled,
        at=AT,
    )


async def _rows(session: AsyncSession, sql: str, **params: object) -> list[dict[str, object]]:
    result = await session.execute(text(sql), params)
    return [dict(row) for row in result.mappings().all()]


# --- insert_publication -----------------------------------------------------------------------


@pytest.mark.parametrize("partial", [False, True])
async def test_the_publication_its_pages_files_and_history_are_written(
    session: AsyncSession, partial: bool
) -> None:
    request_id = await _request(session)
    assembled = _assembled(partial=partial)
    await _insert(session, request_id, assembled)
    page = assembled.pages[0]

    (publication,) = await _rows(
        session,
        "SELECT organization_id, request_id, document_id, public_slug, state::text AS state,"
        " published_at, expires_at, download_terms, ended_at FROM app.publication WHERE id = :id",
        id=assembled.publication_id,
    )
    assert publication == {
        "organization_id": ORG_A,
        "request_id": request_id,
        "document_id": DOCUMENT_A,
        "public_slug": SLUG,
        "state": "published",
        "published_at": AT,
        "expires_at": EXPIRES,
        "download_terms": "download_allowed",
        "ended_at": None,
    }
    (page_row,) = await _rows(
        session,
        "SELECT id, source_page_id, public_number, included_block_ids, is_full_page,"
        " public_sha256, published_at, withdrawn_at FROM app.publication_page"
        " WHERE publication_id = :id",
        id=assembled.publication_id,
    )
    assert page_row == {
        "id": page.publication_page_id,
        "source_page_id": SEALED_A,
        "public_number": 1,
        "included_block_ids": [BLOCK_A] if partial else [],
        "is_full_page": not partial,
        "public_sha256": COPY_SHA,
        "published_at": AT,
        "withdrawn_at": None,
    }
    representations = await _rows(
        session,
        "SELECT id, kind, public_object_key, sha256, page_count, format, reused_archival_file,"
        " cleaning_policy_version, deleted_at, block_id FROM app.public_representation"
        " WHERE publication_page_id = :id ORDER BY kind",
        id=page.publication_page_id,
    )
    expected = sorted(page.representations, key=lambda r: r.kind.value)
    assert len(representations) == 3
    for row, wanted in zip(representations, expected, strict=True):
        assert isinstance(row.pop("id"), UUID)
        assert row == {
            "kind": wanted.kind.value,
            "public_object_key": wanted.public_object_key,
            "sha256": wanted.sha256,
            "page_count": wanted.page_count,
            "format": wanted.format,
            "reused_archival_file": wanted.reused_archival_file,
            "cleaning_policy_version": CLEANING_POLICY_VERSION,
            "deleted_at": None,
            "block_id": wanted.block_id,
        }
    (history,) = await _rows(
        session,
        "SELECT request_id, event, actor_id, occurred_at, details FROM app.publication_history"
        " WHERE publication_id = :id",
        id=assembled.publication_id,
    )
    assert history == {
        "request_id": request_id,
        "event": "PUBLISHED",
        "actor_id": None,
        "occurred_at": AT,
        "details": {
            "file_count": 3,
            "page_count": 1,
            "partial_page_count": 1 if partial else 0,
        },
    }


async def test_existing_publication_reads_the_ids_back(session: AsyncSession) -> None:
    request_id = await _request(session)
    assert await existing_publication(session, ORG_A, request_id) is None
    assembled = _assembled()
    await _insert(session, request_id, assembled)
    assert await existing_publication(session, ORG_A, request_id) == PrivateIds(
        assembled.publication_id, {SEALED_A: assembled.pages[0].publication_page_id}
    )


async def test_another_organisation_sees_nothing(session: AsyncSession) -> None:  # INV-5
    request_id = await _request(session)
    await _insert(session, request_id, _assembled())
    seeded_request = row_id("publication_request", ORG_A)  # with the seeded publication of A
    await set_scope(await _raw(session), org=ORG_B, user=USERS[ORG_B])
    assert await existing_publication(session, ORG_A, request_id) is None
    assert await existing_publication(session, ORG_B, request_id) is None
    assert await existing_publication(session, ORG_A, seeded_request) is None
    # B's own seeded publication stays visible to B.
    assert await existing_publication(session, ORG_B, row_id("publication_request", ORG_B))


async def test_a_page_under_another_number_is_refused(session: AsyncSession) -> None:  # R6
    request_id = await _request(session)
    with pytest.raises(DBAPIError) as refused:
        async with session.begin_nested():
            await _insert(session, request_id, _assembled(number=2))
    assert "public_number_mismatch" in str(refused.value)
    assert await existing_publication(session, ORG_A, request_id) is None


async def test_a_second_publication_of_the_same_request_is_refused(
    session: AsyncSession,
) -> None:
    request_id = await _request(session)
    first = _assembled()
    await _insert(session, request_id, first)
    with pytest.raises(DBAPIError) as refused:
        async with session.begin_nested():
            await _insert(session, request_id, _assembled(slug="autre-slug"))
    assert "request_id" in str(refused.value)
    assert await existing_publication(session, ORG_A, request_id) == PrivateIds(
        first.publication_id, {SEALED_A: first.pages[0].publication_page_id}
    )
