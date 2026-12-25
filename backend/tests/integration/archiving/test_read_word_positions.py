# ruff: noqa: F811 - the imported fixtures are the parameters of the tests
"""`ingestion.api.read_word_positions` (E11.3b3, ADR 0072): the encrypted positions of the words
written by the recognition, read back for the public copy.

The page is sealed and read by the deterministic OCR engine of `test_recognize_ocr`; the file of
positions is then decrypted with the key of the organisation and checked against its clear hash.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.ingestion.api import WordPositionsError, read_word_positions
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    Env,
    _rows,
    client,
    env,
    store,
)
from tests.integration.archiving.test_recognize_ocr import (
    CANARY,
    FakeOcr,
    _page_with,
    _recognize,
    _texts,
)
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker


async def _read(env: Env, sessions: async_sessionmaker[AsyncSession], page: UUID) -> object:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await read_word_positions(uow, env.store, env.provider, ORG_B, [page])


async def test_the_positions_of_a_recognised_block_are_decrypted_and_checked(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", b"\x89PNG fake image"))
    await _recognize(env, sessions, page, FakeOcr())
    (text,) = await _texts(pg, page)
    (row,) = await _rows(
        pg, "SELECT block_id FROM app.page_text WHERE layout_file_id = $1", text["layout_file_id"]
    )
    block = row["block_id"]

    found = await _read(env, sessions, page)

    assert isinstance(found, dict)
    assert set(found) == {block}
    document = found[block]
    assert [w["t"] for w in document["pages"][0]["words"]] == [CANARY, "marché"]


async def test_a_page_never_recognised_has_no_positions(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    page = await _page_with(env, sessions, kimoko_postgres_at_head, people, ("image", b"\x89PNG x"))

    assert await _read(env, sessions, page) == {}


async def test_a_file_whose_clear_hash_differs_is_refused(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _page_with(env, sessions, pg, people, ("image", b"\x89PNG fake image"))
    await _recognize(env, sessions, page, FakeOcr())
    (text,) = await _texts(pg, page)
    await _owner_sql(
        pg,
        ORG_B,
        "UPDATE app.file_object SET sha256 = repeat('0', 64) WHERE id = $1",
        text["layout_file_id"],
    )

    with pytest.raises(WordPositionsError) as refused:
        await _read(env, sessions, page)
    assert refused.value.code == "mismatch"
