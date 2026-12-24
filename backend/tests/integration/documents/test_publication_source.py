"""`read_publication_source` and `organization_brief` with `app_rw` (E11.3b1; INV-5, INV-8).

What the publisher reads to make a public copy: the pages asked, in that order, with their blocks
by position and the number of their sources. RLS keeps the other organisation out. The whole test
runs in one transaction rolled back at the end (the seed of `tests.fixtures.tenants`).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import cast
from uuid import UUID

import asyncpg
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core.db import UnitOfWork, create_engine
from kimoko.core.ids import new_id
from kimoko.modules.documents.api import read_publication_source
from kimoko.modules.identity.api import organization_brief
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.tenants import ORG_B, USERS, row_id, seed_two_organizations, set_scope
from tests.invariants._archived import DOCUMENT_A, ORG_A, SEALED_A, USER_A, archive

pytestmark = pytest.mark.docker

TEXT = '{"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Un"}]}]}'  # noqa: E501


class _Reader:
    """The part of a `UnitOfWork` the reads use: its session, here inside a rolled-back test."""

    def __init__(self, session: AsyncSession, raw: asyncpg.Connection) -> None:
        self.session = session
        self.raw = raw


@pytest.fixture
async def reader(kimoko_postgres_at_head: KimokoPostgres) -> AsyncIterator[_Reader]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=1,
    )
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            await connection.execute(text("SELECT 1"))  # the driver opens its transaction now
            raw = (await connection.get_raw_connection()).driver_connection
            assert isinstance(raw, asyncpg.Connection)
            await seed_two_organizations(raw)
            await set_scope(raw, org=ORG_A, user=USER_A)
            session = AsyncSession(bind=connection, join_transaction_mode="create_savepoint")
            yield _Reader(session, raw)
            await session.close()
            await transaction.rollback()
    finally:
        await engine.dispose()


async def _archived_page_with_blocks(raw: asyncpg.Connection) -> tuple[UUID, UUID, UUID, UUID]:
    """A page of document A with a sourced text block (2) and an unsourced image block (1)."""
    page, text_block, image_block, image = new_id(), new_id(), new_id(), new_id()
    await raw.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, scan_state) VALUES ($1, $2, 'working', $3, 'block_file',"
        " 'image/png', 3, repeat('b', 64), 'clean')",
        image, ORG_A, f"{ORG_A}/source-{image}",
    )  # fmt: skip
    await raw.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by,"
        " title, section_label, author_label, page_date_start, date_precision)"
        " VALUES ($1, $2, $3, 7, $4, 'Lettre', 'Section 1', 'Auteur fictif', '1960-06-30', 'day')",
        page, ORG_A, DOCUMENT_A, USER_A,
    )  # fmt: skip
    await raw.execute(
        "INSERT INTO app.block (id, organization_id, page_id, position, type, text_content,"
        " language) VALUES ($1, $2, $3, 2, 'text', $4::jsonb, 'fr')",
        text_block, ORG_A, page, TEXT,
    )  # fmt: skip
    await raw.execute(
        "INSERT INTO app.block (id, organization_id, page_id, position, type, file_id, caption,"
        " language) VALUES ($1, $2, $3, 1, 'image', $4, 'Légende fictive', 'kg')",
        image_block, ORG_A, page, image,
    )  # fmt: skip
    await raw.execute(
        "INSERT INTO app.block_source (block_id, source_id, organization_id) VALUES ($1, $2, $3)",
        text_block, row_id("source", ORG_A), ORG_A,
    )  # fmt: skip
    await archive(raw, page)
    return page, text_block, image_block, image


async def test_the_pages_asked_come_in_order_with_their_blocks(reader: _Reader) -> None:
    page, text_block, image_block, image_file = await _archived_page_with_blocks(reader.raw)
    uow = cast(UnitOfWork, reader)

    source = await read_publication_source(uow, ORG_A, DOCUMENT_A, [page, SEALED_A])

    assert source is not None
    assert (source.document.id, source.document.slug, source.document.title) == (
        DOCUMENT_A,
        "rls-check",
        "RLS",
    )
    assert source.document.language == "fr"
    assert [p.page.id for p in source.pages] == [page, SEALED_A]  # the order asked
    first = source.pages[0]
    assert first.page.state == "archived"
    assert first.page.number is not None
    assert (first.page.title, first.page.section_label, first.page.author_label) == (
        "Lettre",
        "Section 1",
        "Auteur fictif",
    )
    assert first.page.date_precision == "day"
    assert first.page.archived_at is not None
    assert first.page.archival_file_id is not None
    assert [b.id for b in first.blocks] == [image_block, text_block]  # by position
    image, typed = first.blocks
    assert (image.type, image.caption, image.language, image.source_count) == (
        "image",
        "Légende fictive",
        "kg",
        0,  # INV-8: shown « Non sourcé »
    )
    assert image.file_id == image_file
    assert image.text_content is None
    assert (typed.type, typed.source_count, typed.file_id) == ("text", 1, None)
    assert typed.text_content is not None
    assert typed.text_content["type"] == "doc"
    assert (typed.status, typed.origin, typed.validation_level) == (
        "documented_fact",
        "human",
        "proposed",
    )


async def test_a_page_of_another_document_or_unknown_is_left_out(reader: _Reader) -> None:
    other_document, other_page = new_id(), new_id()
    await reader.raw.execute(
        "INSERT INTO app.document (id, organization_id, slug, title, author_id, origin,"
        " created_by) VALUES ($1, $2, 'autre-fonds', 'Autre', $3, 'direct', $3)",
        other_document, ORG_A, USER_A,
    )  # fmt: skip
    await reader.raw.execute(
        "INSERT INTO app.page (id, organization_id, document_id, draft_position, created_by)"
        " VALUES ($1, $2, $3, 1, $4)",
        other_page, ORG_A, other_document, USER_A,
    )  # fmt: skip

    source = await read_publication_source(
        cast(UnitOfWork, reader), ORG_A, DOCUMENT_A, [other_page, new_id(), SEALED_A, SEALED_A]
    )

    assert source is not None
    assert [p.page.id for p in source.pages] == [SEALED_A]  # once, the others left out


async def test_another_organisation_reads_nothing(reader: _Reader) -> None:
    """INV-5: under the scope of B, the document of A does not exist, even asked by its id."""
    await set_scope(reader.raw, org=ORG_B, user=USERS[ORG_B])
    uow = cast(UnitOfWork, reader)

    assert await read_publication_source(uow, ORG_A, DOCUMENT_A, [SEALED_A]) is None
    assert await read_publication_source(uow, ORG_B, DOCUMENT_A, [SEALED_A]) is None


async def test_the_brief_of_an_organisation(reader: _Reader) -> None:
    """`organization` is global, without RLS (DATABASE_DESIGN.md §6): the brief is read whatever
    the scope; it carries no setting and no private content."""
    uow = cast(UnitOfWork, reader)

    brief = await organization_brief(uow, ORG_A)

    assert brief is not None
    assert (brief.id, brief.slug, brief.name) == (ORG_A, "rls-a", "Organisation A")
    assert brief.public_profile == {}
    await set_scope(reader.raw, org=ORG_B, user=USERS[ORG_B])
    assert (await organization_brief(uow, ORG_A)) is not None  # global table
    assert await organization_brief(uow, new_id()) is None
