"""`SealVerification.examine` on a real sealed page and a real MinIO (E10.3c2, ADR 0063; INV-1,
INV-6). The files of the page are hashed again and read, and nothing is written."""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import secrets
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork
from kimoko.core.tenancy import TenantContext
from kimoko.modules.archiving.api import ExaminedPage, SealVerification
from kimoko.modules.publication.domain.inspection import Inspection, inspect
from kimoko.modules.storage.api import Bucket
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    CANARY,
    Env,
    _one,
    client,
    env,
    store,
)
from tests.integration.archiving.test_seal_verify_api import _rows, _sealed_page
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker


async def _examine(
    env: Env, sessions: async_sessionmaker[AsyncSession], people: dict[str, UUID], page: UUID
) -> ExaminedPage[Inspection] | None:
    context = TenantContext.for_member(ORG_B, people["sub-ben"], ["author"], mfa=True)
    async with UnitOfWork(sessions, context.db_scope()) as uow:
        return await SealVerification(env.store, env.provider).examine(uow, ORG_B, page, inspect)


async def _written(pg: KimokoPostgres) -> tuple[int, int]:
    checks = await _rows(pg, "SELECT count(*) AS n FROM app.fixity_check")
    journal = await _rows(
        pg, "SELECT count(*) AS n FROM app.audit_log WHERE operation::text LIKE 'FIXITY%'"
    )
    return checks[0]["n"], journal[0]["n"]


async def test_an_intact_page_is_examined_file_by_file_and_nothing_is_written(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    before = await _written(pg)

    examined = await _examine(env, sessions, people, page)

    assert examined is not None
    assert examined.sealed
    assert len(examined.files) == 2  # the PDF/A and the image used twice, without the manifest
    assert {f.outcome for f in examined.files} == {"ok"}
    # the files of these tests are stand-ins, not real PDF or images: only that they were read
    assert all(f.inspection is not None for f in examined.files)
    assert await _written(pg) == before  # no check, no journal entry
    assert CANARY not in repr(examined)


async def test_an_altered_file_is_a_mismatch_and_is_not_read(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    (row,) = await _rows(
        pg,
        "SELECT object_key FROM app.file_object WHERE bucket = 'archive'"
        " AND role::text = 'archival_rendition' AND object_key LIKE '%' || $1 || '%'",
        str(page),
    )
    await env.store.put_stream(
        Bucket.ARCHIVE, row["object_key"], _one(secrets.token_bytes(200)), overwrite=True
    )

    examined = await _examine(env, sessions, people, page)

    assert examined is not None
    assert examined.sealed  # the manifest is intact
    altered = [f for f in examined.files if f.outcome != "ok"]
    assert [f.media_type for f in altered] == ["application/pdf"]
    assert altered[0].outcome in ("mismatch", "unreadable")
    assert altered[0].inspection is None  # an altered file is never read
    assert all(f.inspection is not None for f in examined.files if f.outcome == "ok")


async def test_a_text_changed_in_the_database_makes_the_manifest_disagree(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    await _owner_sql(pg, ORG_B, "ALTER TABLE app.block DISABLE TRIGGER USER")
    try:
        await _owner_sql(
            pg,
            ORG_B,
            "UPDATE app.block SET text_plain = 'Un autre texte' WHERE page_id = $1"
            " AND type = 'text'",
            page,
        )
    finally:
        await _owner_sql(pg, ORG_B, "ALTER TABLE app.block ENABLE TRIGGER USER")

    examined = await _examine(env, sessions, people, page)

    assert examined is not None
    assert not examined.sealed


async def test_a_page_that_is_not_sealed_has_nothing_to_examine(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    assert await _examine(env, sessions, people, UUID(int=1)) is None
