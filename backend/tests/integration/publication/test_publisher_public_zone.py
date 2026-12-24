"""The publisher's writes in `kimoko_public` and the bucket `public` (E11.3a; DATABASE_DESIGN §16).

On the real roles: `publisher_writer` writes, `public_reader` cannot (INV-3). Every write is
idempotent (`ON CONFLICT … DO UPDATE`); after `write_publication`, `pub` holds exactly the given
content of the publication; `withdraw_publication` applies H-23. Each database test runs in a
transaction rolled back at the end.
"""

# ruff: noqa: S608 - constant SQL of the test, values are bound parameters
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from kimoko.core import db
from kimoko.modules.publication.publisher.assembly import PublicIds
from kimoko.modules.publication.publisher.bucket import PublicBucket
from kimoko.modules.publication.publisher.cache import NullCachePurger
from kimoko.modules.publication.publisher.repositories.public_zone import (
    active_publication_by_slug,
    active_publication_ids,
    withdraw_publication,
    write_publication,
)
from kimoko.modules.publication.publisher.rows import (
    PubBlock,
    PublicationContent,
    PubOaiRecord,
    PubOrganization,
    PubPage,
    PubPublication,
)
from kimoko.modules.publication.publisher.zone import PublicZone
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

ORG = UUID("0193a1b2-0000-7000-8000-0000000000a1")
OTHER_ORG = UUID("0193a1b2-0000-7000-8000-0000000000a2")
PUBLICATION = UUID("0193a1b2-0000-7000-8000-0000000000b1")
OTHER_PUBLICATION = UUID("0193a1b2-0000-7000-8000-0000000000b2")
PAGE_1 = UUID("0193a1b2-0000-7000-8000-0000000000c1")
PAGE_2 = UUID("0193a1b2-0000-7000-8000-0000000000c2")
PRIVATE_BLOCK = UUID("0193a1b2-0000-7000-8000-0000000000d1")  # never written
AT = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 23, 11, 0, tzinfo=UTC)
SHA = "b" * 64
OAI_ID = "oai:kimoko.test:fonds-test/journal"


def _page(page_id: UUID, number: int, *, title: str | None, text_: str) -> PubPage:
    return PubPage(
        id=page_id,
        number=number,
        title=title,
        page_date_start=date(1960, 8, 15),
        archived_at=AT,
        citation=f"Journal, page {number}, archivée le 23/12/2026",
        public_identifier=f"fonds-test/journal/p/{number}",
        is_partial=number == 2,
        public_copy_key=f"{ORG}/{PUBLICATION}/{page_id}/public_copy/{SHA}.pdf",
        public_sha256=SHA,
        public_text=text_,
        blocks=(
            PubBlock(
                position=1,
                type="text",
                status="documented_fact",
                origin="human",
                validation_level="validated",
                is_unsourced=False,
                text_html="<p>Indépendance</p>",
                sources=({"label": "Archives nationales"},),
            ),
            PubBlock(
                position=2,
                type="text",
                status="interpretation",
                origin="human",
                validation_level="proposed",
                is_unsourced=True,
                text_html="<p>Lecture</p>",
            ),
        ),
    )


def _content(*pages: PubPage, title: str = "Journal de Brazzaville") -> PublicationContent:
    return PublicationContent(
        organization=PubOrganization(id=ORG, slug="fonds-test", name="Fonds de test"),
        publication=PubPublication(
            id=PUBLICATION,
            organization_id=ORG,
            slug="journal",
            title=title,
            category="presse",
            doc_type="journal",
            published_at=AT,
            download_terms="view_only",
            public_page_count=len(pages),
        ),
        pages=pages,
        oai_record=PubOaiRecord(
            identifier=OAI_ID, set_spec="fonds-test", metadata_dc={"title": [title]}
        ),
    )


PAGES = (
    _page(PAGE_1, 1, title="Une", text_="indépendance proclamée"),
    _page(PAGE_2, 2, title=None, text_="lecture du discours"),
)


def _engine(pg: KimokoPostgres, role: str) -> AsyncEngine:
    return db.create_engine(
        f"postgresql://{role}@{pg.host}:{pg.port}/kimoko_public",
        SecretStr(pg.passwords[role]),
        application_name="kimoko-test",
        pool_size=1,
    )


async def _session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    session = db.session_factory(engine)()
    await session.begin()
    try:
        yield session
    finally:
        await session.rollback()
        await session.close()
        await engine.dispose()


@pytest.fixture
async def writer(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[AsyncSession]:
    async for session in _session(_engine(kimoko_postgres_at_head, "publisher_writer")):
        yield session


@pytest.fixture
async def reader(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[AsyncSession]:
    async for session in _session(_engine(kimoko_postgres_at_head, "public_reader")):
        yield session


async def _count(session: AsyncSession, sql: str) -> int:
    return int((await session.execute(text(sql), {"p": PUBLICATION})).scalar_one())


async def _counts(session: AsyncSession) -> dict[str, int]:
    pages = "SELECT id FROM pub.page WHERE publication_id = :p"
    return {
        "organization": await _count(session, "SELECT count(*) FROM pub.organization"),
        "publication": await _count(session, "SELECT count(*) FROM pub.publication"),
        "page": await _count(session, f"SELECT count(*) FROM ({pages}) p"),
        "block": await _count(
            session, f"SELECT count(*) FROM pub.block WHERE page_id IN ({pages})"
        ),
        "search_entry": await _count(
            session, "SELECT count(*) FROM pub.search_entry WHERE publication_id = :p"
        ),
        "oai_record": await _count(
            session, "SELECT count(*) FROM pub.oai_record WHERE publication_id = :p"
        ),
    }


async def _block_ids(session: AsyncSession) -> set[UUID]:
    rows = await session.execute(
        text(
            "SELECT b.id FROM pub.block b JOIN pub.page p ON p.id = b.page_id"
            " WHERE p.publication_id = :p"
        ),
        {"p": PUBLICATION},
    )
    return {row[0] for row in rows}


# --- write_publication ---------------------------------------------------------------------


async def test_a_publication_is_written_whole(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    assert await _counts(writer) == {
        "organization": 1,
        "publication": 1,
        "page": 2,
        "block": 4,
        "search_entry": 2,
        "oai_record": 1,
    }
    row = (
        await writer.execute(
            text(
                "SELECT is_active, updated_at, public_page_count FROM pub.publication WHERE id = :p"
            ),
            {"p": PUBLICATION},
        )
    ).one()
    assert tuple(row) == (True, AT, 2)
    oai = (
        await writer.execute(
            text(
                "SELECT datestamp, is_deleted, metadata_dc FROM pub.oai_record"
                " WHERE identifier = :i"
            ),
            {"i": OAI_ID},
        )
    ).one()
    assert tuple(oai) == (AT, False, {"title": ["Journal de Brazzaville"]})
    unsourced = await writer.execute(
        text(
            "SELECT position, is_unsourced, sources FROM pub.block WHERE page_id = :page"
            " ORDER BY position"
        ),
        {"page": PAGE_1},
    )
    assert [tuple(r) for r in unsourced] == [
        (1, False, [{"label": "Archives nationales"}]),
        (2, True, []),
    ]


async def test_writing_twice_leaves_the_same_rows_with_new_block_ids(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    first_counts, first_blocks = await _counts(writer), await _block_ids(writer)
    await write_publication(writer, _content(*PAGES), at=LATER)
    assert await _counts(writer) == first_counts
    second_blocks = await _block_ids(writer)
    assert len(second_blocks) == 4
    assert first_blocks.isdisjoint(second_blocks)  # written again, new UUIDv7
    assert PRIVATE_BLOCK not in first_blocks | second_blocks
    updated = await writer.execute(
        text("SELECT updated_at FROM pub.publication WHERE id = :p"), {"p": PUBLICATION}
    )
    assert updated.scalar_one() == LATER
    datestamp = await writer.execute(
        text("SELECT datestamp FROM pub.oai_record WHERE identifier = :i"), {"i": OAI_ID}
    )
    assert datestamp.scalar_one() == LATER


async def test_a_change_of_content_is_applied(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    shorter = replace(PAGES[0], blocks=PAGES[0].blocks[:1], citation="Nouvelle citation")
    await write_publication(writer, _content(shorter, PAGES[1], title="Nouveau titre"), at=LATER)
    title = await writer.execute(
        text("SELECT title FROM pub.publication WHERE id = :p"), {"p": PUBLICATION}
    )
    assert title.scalar_one() == "Nouveau titre"
    page = await writer.execute(
        text(
            "SELECT citation, (SELECT count(*) FROM pub.block WHERE page_id = :page)"
            " FROM pub.page WHERE id = :page"
        ),
        {"page": PAGE_1},
    )
    assert tuple(page.one()) == ("Nouvelle citation", 1)


async def test_a_page_left_out_goes_with_its_blocks_and_search_entry(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    await write_publication(writer, _content(PAGES[0]), at=LATER)
    counts = await _counts(writer)
    assert (counts["page"], counts["block"], counts["search_entry"]) == (1, 2, 1)
    gone = await writer.execute(
        text(
            "SELECT (SELECT count(*) FROM pub.page WHERE id = :page)"
            " + (SELECT count(*) FROM pub.block WHERE page_id = :page)"
            " + (SELECT count(*) FROM pub.search_entry WHERE page_id = :page)"
        ),
        {"page": PAGE_2},
    )
    assert gone.scalar_one() == 0


async def test_a_publication_with_no_page_left_keeps_none(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    await write_publication(writer, _content(), at=LATER)
    counts = await _counts(writer)
    assert (counts["page"], counts["block"], counts["search_entry"]) == (0, 0, 0)


async def test_the_search_entry_takes_the_page_title_else_the_publication_s(
    writer: AsyncSession,
):
    await write_publication(writer, _content(*PAGES), at=AT)
    rows = await writer.execute(
        text(
            "SELECT page_id, title_cache, category, doc_type, page_date_start, organization_id,"
            " search_vector @@ to_tsquery('pub.french_unaccent', 'independance')"
            " FROM pub.search_entry WHERE publication_id = :p ORDER BY page_id"
        ),
        {"p": PUBLICATION},
    )
    assert [tuple(r) for r in rows] == [
        (PAGE_1, "Une", "presse", "journal", date(1960, 8, 15), ORG, True),
        (PAGE_2, "Journal de Brazzaville", "presse", "journal", date(1960, 8, 15), ORG, False),
    ]


async def test_public_reader_cannot_write(reader: AsyncSession):
    with pytest.raises(DBAPIError, match="permission denied"):
        await write_publication(reader, _content(*PAGES), at=AT)


# --- withdraw_publication, active_publication_ids ------------------------------------------


async def test_a_withdrawal_removes_the_pages_and_keeps_the_publication_inactive(
    writer: AsyncSession,
):
    await write_publication(writer, _content(*PAGES), at=AT)
    await withdraw_publication(writer, PUBLICATION, at=LATER)
    counts = await _counts(writer)
    assert (counts["publication"], counts["page"], counts["block"]) == (1, 0, 0)
    assert (counts["search_entry"], counts["oai_record"]) == (0, 1)
    publication = await writer.execute(
        text("SELECT is_active, public_page_count, updated_at FROM pub.publication WHERE id = :p"),
        {"p": PUBLICATION},
    )
    assert tuple(publication.one()) == (False, 0, LATER)
    oai = await writer.execute(
        text("SELECT is_deleted, metadata_dc, datestamp FROM pub.oai_record WHERE identifier = :i"),
        {"i": OAI_ID},
    )
    assert tuple(oai.one()) == (True, None, LATER)


async def test_a_withdrawal_is_idempotent(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    await withdraw_publication(writer, PUBLICATION, at=LATER)
    await withdraw_publication(writer, PUBLICATION, at=datetime(2026, 12, 24, tzinfo=UTC))
    oai = await writer.execute(
        text("SELECT is_deleted, datestamp FROM pub.oai_record WHERE identifier = :i"),
        {"i": OAI_ID},
    )
    # The deletion date stays the first one: OAI harvesters saw it then (DB-26).
    assert tuple(oai.one()) == (True, LATER)


async def test_withdrawing_an_unknown_publication_is_no_error(writer: AsyncSession):
    await withdraw_publication(writer, OTHER_PUBLICATION, at=AT)


async def test_a_withdrawn_publication_is_written_again_active(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    await withdraw_publication(writer, PUBLICATION, at=LATER)
    await write_publication(writer, _content(*PAGES), at=LATER)
    assert await active_publication_ids(writer, ORG) == [PUBLICATION]
    oai = await writer.execute(
        text("SELECT is_deleted FROM pub.oai_record WHERE identifier = :i"), {"i": OAI_ID}
    )
    assert oai.scalar_one() is False


async def test_active_publications_are_those_of_the_organisation_only(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    other = PublicationContent(
        organization=PubOrganization(id=OTHER_ORG, slug="autre-fonds", name="Autre fonds"),
        publication=PubPublication(
            id=OTHER_PUBLICATION,
            organization_id=OTHER_ORG,
            slug="journal",
            title="Autre",
            published_at=AT,
            download_terms="view_only",
            public_page_count=0,
        ),
        pages=(),
        oai_record=PubOaiRecord(
            identifier="oai:kimoko.test:autre-fonds/journal",
            set_spec="autre-fonds",
            metadata_dc={"title": ["Autre"]},
        ),
    )
    await write_publication(writer, other, at=AT)
    assert await active_publication_ids(writer, ORG) == [PUBLICATION]
    assert await active_publication_ids(writer, OTHER_ORG) == [OTHER_PUBLICATION]
    await withdraw_publication(writer, PUBLICATION, at=LATER)
    assert await active_publication_ids(writer, ORG) == []


# --- PublicZone.check, PublicBucket --------------------------------------------------------

PUBLIC_BUCKET = "t-public"


@pytest.fixture(scope="module")
def public_bucket(kimoko_minio: KimokoMinio) -> str:
    client = kimoko_minio.client()
    existing = {b["Name"] for b in client.list_buckets().get("Buckets", [])}
    if PUBLIC_BUCKET not in existing:
        client.create_bucket(Bucket=PUBLIC_BUCKET)
    return PUBLIC_BUCKET


def _bucket(minio: KimokoMinio, name: str) -> PublicBucket:
    return PublicBucket(
        endpoint=minio.endpoint,
        bucket=name,
        access_key=minio.access_key,
        secret_key=minio.secret_key,
    )


def _zone(pg: KimokoPostgres, role: str, bucket: PublicBucket) -> PublicZone:
    engine = _engine(pg, role)
    return PublicZone(
        engine=engine,
        sessions=db.session_factory(engine),
        bucket=bucket,
        purger=NullCachePurger(),
    )


async def test_the_zone_of_publisher_writer_passes_its_check(
    kimoko_postgres_at_head: KimokoPostgres, kimoko_minio: KimokoMinio, public_bucket: str
):
    zone = _zone(kimoko_postgres_at_head, "publisher_writer", _bucket(kimoko_minio, public_bucket))
    try:
        await zone.check()
    finally:
        await zone.close()


async def test_a_zone_opened_as_public_reader_is_refused(
    kimoko_postgres_at_head: KimokoPostgres, kimoko_minio: KimokoMinio, public_bucket: str
):
    zone = _zone(kimoko_postgres_at_head, "public_reader", _bucket(kimoko_minio, public_bucket))
    try:
        with pytest.raises(RuntimeError, match="publisher_writer"):
            await zone.check()
    finally:
        await zone.close()


async def test_an_object_is_written_once_then_left_as_it_is(
    kimoko_minio: KimokoMinio, public_bucket: str
):
    bucket = _bucket(kimoko_minio, public_bucket)
    key = f"{ORG}/{PUBLICATION}/{PAGE_1}/public_text/{SHA}.txt"
    assert await bucket.exists(key) is False
    assert await bucket.put(key, b"premier", content_type="text/plain; charset=utf-8") is True
    assert await bucket.put(key, b"second", content_type="text/plain; charset=utf-8") is False
    stored = kimoko_minio.client().get_object(Bucket=public_bucket, Key=key)
    assert stored["Body"].read() == b"premier"
    assert stored["ContentType"] == "text/plain; charset=utf-8"
    assert await bucket.exists(key) is True
    await bucket.delete(key)
    assert await bucket.exists(key) is False
    await bucket.delete(key)  # idempotent


async def test_the_bucket_check_passes_on_the_bucket_and_fails_without_it(
    kimoko_minio: KimokoMinio, public_bucket: str
):
    await _bucket(kimoko_minio, public_bucket).check()
    with pytest.raises(Exception, match="NoSuchBucket"):
        await _bucket(kimoko_minio, "t-absent").check()


# --- active_publication_by_slug (E11.3b2, ADR 0072 decision 1) ------------------------------


async def test_the_active_publication_of_a_slug_gives_its_pages_by_number(writer: AsyncSession):
    assert await active_publication_by_slug(writer, ORG, "journal") is None
    await write_publication(writer, _content(*PAGES), at=AT)
    assert await active_publication_by_slug(writer, ORG, "journal") == PublicIds(
        PUBLICATION, {1: PAGE_1, 2: PAGE_2}
    )
    assert await active_publication_by_slug(writer, ORG, "autre") is None
    assert await active_publication_by_slug(writer, OTHER_ORG, "journal") is None


async def test_a_withdrawn_publication_is_not_taken_again(writer: AsyncSession):
    await write_publication(writer, _content(*PAGES), at=AT)
    await withdraw_publication(writer, PUBLICATION, at=LATER)
    assert await active_publication_by_slug(writer, ORG, "journal") is None
