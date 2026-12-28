# ruff: noqa: F811, S608  (the fixtures are imported by name; constant SQL of the test)
"""The public row follows the options changed by `PATCH /publications/{id}` (E12.1c2, ADR 0085;
R17, H-03, API-17, ADR 0073, INV-1, INV-3).

Real private and public databases; the publication is made by the real publisher with the fakes
of `test_publisher_service.py` (bucket, purge, copy maker, archived files), its options changed
through the service by the author, then handled as `publication.update_public_options` does.
A copy made again afterwards (`publisher rebuild`, resumption) must still match the records.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.etag import etag_of
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.publication.events import PublicationUpdated
from kimoko.modules.publication.publisher import handlers
from kimoko.modules.publication.publisher.ending import clear_public_copy
from kimoko.modules.publication.publisher.options import update_public_options
from kimoko.modules.publication.publisher.rebuild import (
    rebuild_organization,
    republish_publication,
)
from kimoko.modules.publication.services.lifecycle import PublicationLifecycleService
from kimoko.modules.publication.services.options import PublicationOptionsService
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_future_pages import owner_sql
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_service import (  # noqa: F401
    PUB_TABLES,
    PUBLISHED_TEXT,
    Zone,
    _archive,
    _page,
    _publish,
    _ready,
    _tools,
    zone,
)

pytestmark = pytest.mark.docker

LATER = datetime(2099, 6, 30, tzinfo=UTC)
REASON = "Signalement reçu, contenu à vérifier par la modération."


async def _online(world: World, zone: Zone) -> UUID:
    await _page(world, _text(PUBLISHED_TEXT), recognized={0: PUBLISHED_TEXT})
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    return outcome.publication_id


async def _change(world: World, publication_id: UUID, **changes: Any) -> bool:
    ((updated_at,),) = await world.sql(
        "SELECT r.updated_at FROM app.publication p JOIN app.publication_request r"
        " ON r.id = p.request_id WHERE p.id = $1",
        publication_id,
    )
    return await PublicationOptionsService(world.sessions).update(
        world.policy(),
        publication_id,
        if_match=etag_of(publication_id, updated_at),
        changes=changes,
    )


async def _apply(world: World, zone: Zone, publication_id: UUID) -> bool:
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        return await update_public_options(
            uow, zone.zone, organization_id=ORG_B, publication_id=publication_id
        )


async def _public_row(zone: Zone, publication_id: UUID) -> Any:
    ((raw,),) = await zone.sql(
        "SELECT row_to_json(t)::text FROM pub.publication t WHERE id = $1", publication_id
    )
    return json.loads(raw)


async def _others(zone: Zone) -> str:
    """Every public row but the publication's: a change of options touches none of them."""
    rows = []
    for table in PUB_TABLES:
        if table == "publication":
            continue
        rows += [r[0] for r in await zone.sql(f"SELECT row_to_json(t)::text FROM pub.{table} t")]
    return "\n".join(sorted(rows))


def _admin(world: World) -> Any:
    return world.policy("sub-dan", "org_admin")


async def test_the_public_row_takes_the_new_options_and_the_cache_forgets_it(
    world: World, zone: Zone
):
    publication_id = await _online(world, zone)
    before, others, objects = (
        await _public_row(zone, publication_id),
        await _others(zone),
        dict(zone.bucket.objects),
    )
    zone.purger.purged.clear()
    assert await _change(world, publication_id, expires_at=LATER, download_terms="download_allowed")

    assert await _apply(world, zone, publication_id) is True

    after = await _public_row(zone, publication_id)
    assert after["expires_at"].startswith("2099-06-30")
    assert after["download_terms"] == "download_allowed"
    assert after["updated_at"] >= before["updated_at"]
    unchanged = {"expires_at", "download_terms", "updated_at"}
    assert {k: v for k, v in after.items() if k not in unchanged} == {
        k: v for k, v in before.items() if k not in unchanged
    }
    assert await _others(zone) == others  # pages, blocks, search, OAI: untouched
    assert zone.bucket.objects == objects  # no file made again
    assert zone.purger.purged == [publication_id]
    assert await _apply(world, zone, publication_id) is True  # a replay: the same values


async def test_a_copy_made_again_after_a_change_matches_the_records(world: World, zone: Zone):
    """ADR 0073: the request and the publication changed together, `publisher rebuild` finds the
    copy it makes equal to the recorded one (no `mismatch`)."""
    publication_id = await _online(world, zone)
    assert await _change(world, publication_id, expires_at=LATER, download_terms="download_allowed")
    assert await _apply(world, zone, publication_id) is True
    row = await _public_row(zone, publication_id)

    report = await rebuild_organization(
        world.sessions, zone.zone, _tools(await _archive(world)), ORG_B
    )

    assert report.rebuilt == [publication_id]
    assert (report.refused, report.withdrawn) == ({}, [])
    assert report.complete
    rebuilt = await _public_row(zone, publication_id)
    assert (rebuilt["expires_at"], rebuilt["download_terms"]) == (
        row["expires_at"],
        "download_allowed",
    )


async def test_canary_a_change_while_suspended_writes_nothing_public_and_resumption_takes_it(
    world: World, zone: Zone
):
    publication_id = await _online(world, zone)
    lifecycle = PublicationLifecycleService(world.sessions)
    await lifecycle.suspend(_admin(world), publication_id, REASON)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        assert await clear_public_copy(
            uow, zone.zone, organization_id=ORG_B, publication_id=publication_id
        )
    dump, objects = await zone.dump(), dict(zone.bucket.objects)
    zone.purger.purged.clear()

    assert await _change(world, publication_id, download_terms="download_allowed")
    assert await _apply(world, zone, publication_id) is False

    assert await zone.dump() == dump  # nothing public while suspended (API-17)
    assert zone.bucket.objects == objects
    assert zone.purger.purged == []
    await lifecycle.resume(_admin(world), publication_id)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        made = await republish_publication(
            uow, zone.zone, _tools(await _archive(world)), ORG_B, publication_id
        )
    assert made is True
    assert (await _public_row(zone, publication_id))["download_terms"] == "download_allowed"


async def test_the_daily_expiry_follows_the_new_end_date(world: World, zone: Zone):
    """Due by the old date (set by SQL), prolonged before the daily task runs: not expired."""
    publication_id = await _online(world, zone)
    ((request_id,),) = await world.sql(
        "SELECT request_id FROM app.publication WHERE id = $1", publication_id
    )
    for table, row_id in (("publication", publication_id), ("publication_request", request_id)):
        await owner_sql(
            world,
            f"UPDATE app.{table} SET expires_at = now() - interval '1 hour' WHERE id = $1",
            row_id,
        )
    assert await _change(world, publication_id, expires_at=LATER)

    expired = await PublicationLifecycleService(world.sessions).expire_due([ORG_B])

    assert expired == 0
    ((state,),) = await world.sql(
        "SELECT state::text FROM app.publication WHERE id = $1", publication_id
    )
    assert state == "published"


async def test_the_handler_refuses_to_run_outside_worker_publisher():
    received: Any = type(
        "Received",
        (),
        {
            "organization_id": ORG_B,
            "resources": JobResources(sessions=None),  # type: ignore[arg-type]
            "event": PublicationUpdated(
                publication_id=new_id(),
                request_id=new_id(),
                document_id=new_id(),
                future_pages_on=False,
            ),
        },
    )()
    with pytest.raises(RuntimeError, match="worker-publisher"):
        await handlers.update_options(None, received)  # type: ignore[arg-type]
