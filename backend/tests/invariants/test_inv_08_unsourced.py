# ruff: noqa: F811  (the fixtures are imported by name)
"""INV-8: a published block without a source shows « Non sourcé ».

Decision C of E12.4 (ADR 0090): a source that is a withdrawn page no longer counts. The read the
publisher makes the copy from (`read_publication_source`) counts the live sources only, so a copy
made again shows « Non sourcé »; the copy online is set by `publication.on_page_withdrawn`; nothing
private is written. Structurally, `pub.block.is_unsourced` is `NOT NULL`.
"""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.documents.api import read_publication_source
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_page_withdrawn import (
    _cited,
    _unsourced,
    _withdraw,
    _withdrawn,
)
from tests.integration.publication.test_publisher_service import (  # noqa: F401
    Zone,
    _page,
    _publish,
    _ready,
    zone,
)

pytestmark = pytest.mark.docker


async def _source_count(world: World, page_id: UUID) -> int:
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        source = await read_publication_source(uow, ORG_B, world.document, [page_id])
    assert source is not None
    ((block,),) = [page.blocks for page in source.pages]
    return block.source_count


async def test_a_withdrawn_page_is_no_source_of_a_copy_made_again(world: World):
    cited, _ = await _page(world, _text("page citée"))
    citing = await _cited(world, cited, "bloc sourcé par la page citée")
    assert await _source_count(world, citing) == 1
    rows = await world.sql("SELECT row_to_json(s)::text FROM app.block_source s")

    await _withdraw(world, cited)

    assert await _source_count(world, citing) == 0
    assert await world.sql("SELECT row_to_json(s)::text FROM app.block_source s") == rows


async def test_the_copy_online_shows_unsourced_once_its_only_source_is_withdrawn(
    world: World, zone: Zone
):
    cited, _ = await _page(world, _text("page citée"))
    await _cited(world, cited, "bloc sourcé par la page citée")
    request_id, run_id = await _ready(world)
    assert await _publish(world, zone, request_id, run_id) is not None
    assert (await _unsourced(zone))[2] == [False]

    await _withdrawn(world, zone, cited)

    assert (await _unsourced(zone))[2] == [True]


async def test_is_unsourced_is_never_null(zone: Zone):
    ((nullable,),) = await zone.sql(
        "SELECT is_nullable FROM information_schema.columns"
        " WHERE table_schema = 'pub' AND table_name = 'block' AND column_name = 'is_unsourced'"
    )
    assert nullable == "NO"
