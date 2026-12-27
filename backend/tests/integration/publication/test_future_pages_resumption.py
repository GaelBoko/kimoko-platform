# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""The future pages caught up when a suspended publication is resumed (E12.1b, ADR 0084; R15,
H-03, INV-11).

While suspended, a publication takes no future page, and the publisher leaves aside a page whose
campaign was ready. On resumption, `publication.on_publication_resumed` announces those pages
again (`announce_ready_pages`), then runs the campaigns of the pages archived meanwhile.
Real private database; the publication is written by SQL as the publisher leaves it.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.publication import handlers
from kimoko.modules.publication.events import PublicationResumed
from kimoko.modules.publication.services.future_pages import announce_ready_pages
from kimoko.modules.publication.services.lifecycle import PublicationLifecycleService
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C
from tests.integration.publication.test_future_pages import (
    FAILING,
    Published,
    _received,
    check,
    owner_sql,
    page_ready_events,
    page_runs,
    published,
)
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker

REASON = "Signalement reçu, contenu à vérifier par la modération."


def _admin(world: World) -> Any:
    return world.policy("sub-dan", "org_admin")


async def _suspend(world: World, pub: Published) -> None:
    await PublicationLifecycleService(world.sessions).suspend(
        _admin(world), pub.publication_id, REASON
    )


async def _resume(world: World, pub: Published) -> None:
    await PublicationLifecycleService(world.sessions).resume(_admin(world), pub.publication_id)


async def _announce(world: World, pub: Published, org: UUID = ORG_B) -> list[UUID]:
    async with UnitOfWork(world.sessions, DbScope.for_organization(org)) as uow:
        return await announce_ready_pages(
            uow, org, request_id=pub.request_id, publication_id=pub.publication_id
        )


async def test_a_page_ready_before_the_suspension_is_announced_again(world: World):
    """Its campaign passed, then the publication was suspended before the publisher added it: the
    publisher skipped it and no later archive would check it again."""
    await world.page(_text("première"))
    pub = await published(world)
    future, _ = await world.page(_text("ajoutée plus tard"))
    (outcome,) = await check(world)
    assert outcome.ready
    await _suspend(world, pub)

    assert await _announce(world, pub) == []  # still suspended: nothing
    await _resume(world, pub)
    announced = await _announce(world, pub)

    assert announced == [future]
    first, again = await page_ready_events(world)
    assert again == first  # the same page, the same campaign: the publisher checks again
    assert again["run_id"] == str(outcome.run_id)


async def test_a_blocked_page_is_not_announced(world: World):
    await world.page(_text("première"))
    pub = await published(world)
    await world.page(_text("bloquée"))
    (blocked,) = await check(world, FAILING)
    assert not blocked.ready
    await _suspend(world, pub)
    await _resume(world, pub)

    assert await _announce(world, pub) == []
    assert await page_ready_events(world) == []


async def test_another_organisation_announces_nothing(world: World):
    await world.page(_text("première"))
    pub = await published(world)
    await world.page(_text("ajoutée plus tard"))
    await check(world)
    events = await page_ready_events(world)

    assert await _announce(world, pub, ORG_C) == []  # RLS: the request is not found
    assert await page_ready_events(world) == events


async def test_the_automatic_publication_turned_off_announces_nothing(world: World):
    await world.page(_text("première"))
    pub = await published(world)
    await world.page(_text("ajoutée plus tard"))
    await check(world)
    await owner_sql(
        world,
        "UPDATE app.organization SET settings = $1::jsonb WHERE id = $2",
        '{"publication.auto_publish_future_pages": false}',
        ORG_B,
    )

    assert await _announce(world, pub) == []


async def test_the_handler_runs_the_campaign_of_a_page_archived_during_the_suspension(
    world: World,
):
    await world.page(_text("première"))
    pub = await published(world)
    await _suspend(world, pub)
    during, _ = await world.page(_text("archivée pendant la suspension"))
    assert await check(world) == []  # suspended: no campaign
    await _resume(world, pub)

    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await handlers.on_publication_resumed(
            uow,
            _received(
                PublicationResumed(
                    publication_id=pub.publication_id,
                    request_id=pub.request_id,
                    document_id=world.document,
                )
            ),
        )

    # No settings in the job: the rules on files are skipped, never passed (INV-11).
    assert [(r["page_id"], r["overall_outcome"]) for r in await page_runs(world)] == [
        (during, "skipped")
    ]
    assert await page_ready_events(world) == []
