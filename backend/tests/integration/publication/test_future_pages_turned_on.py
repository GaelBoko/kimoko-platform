# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""The future pages caught up when a change of options turns them on (E12.1c2, ADR 0085; R15,
H-03, INV-11).

While `include_future_pages` is off, a page archived after the campaign gets none. When the
author turns it on (`PATCH /publications/{id}`), `publication.on_publication_updated` runs the
campaigns of those pages, as on resumption; any other change does nothing. Real private
database; the publication is written by SQL as the publisher leaves it.
"""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.etag import etag_of
from kimoko.modules.publication import handlers
from kimoko.modules.publication.events import PublicationUpdated
from kimoko.modules.publication.services.options import PublicationOptionsService
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_future_pages import (
    Published,
    _received,
    check,
    page_ready_events,
    page_runs,
    published,
)
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker


async def _turn_on(world: World, pub: Published) -> None:
    ((updated_at,),) = await world.sql(
        "SELECT updated_at FROM app.publication_request WHERE id = $1", pub.request_id
    )
    assert await PublicationOptionsService(world.sessions).update(
        world.policy(),
        pub.publication_id,
        if_match=etag_of(pub.publication_id, updated_at),
        changes={"include_future_pages": True},
    )


async def _handle(world: World, pub: Published, *, on: bool) -> None:
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await handlers.on_publication_updated(
            uow,
            _received(
                PublicationUpdated(
                    publication_id=pub.publication_id,
                    request_id=pub.request_id,
                    document_id=world.document,
                    future_pages_on=on,
                )
            ),
        )


async def _archived_while_off(world: World) -> tuple[Published, UUID]:
    await world.page(_text("première"))
    pub = await published(world, include=False)
    later, _ = await world.page(_text("archivée pendant que les pages futures sont exclues"))
    assert await check(world) == []  # off: no campaign
    return pub, later


async def test_turning_the_future_pages_on_runs_the_campaign_of_a_page_left_aside(world: World):
    pub, later = await _archived_while_off(world)
    await _turn_on(world, pub)

    await _handle(world, pub, on=True)

    # No settings in the job: the rules on files are skipped, never passed (INV-11).
    assert [(r["page_id"], r["overall_outcome"]) for r in await page_runs(world)] == [
        (later, "skipped")
    ]
    assert await page_ready_events(world) == []


async def test_another_change_does_nothing(world: World):
    pub, _ = await _archived_while_off(world)

    await _handle(world, pub, on=False)

    assert await page_runs(world) == []
