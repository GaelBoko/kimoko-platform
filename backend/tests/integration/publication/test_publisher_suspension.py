# ruff: noqa: F811, S608  (the fixtures are imported by name; constant SQL of the test)
"""A suspended publication leaves the public zone, a resumed one comes back as it was recorded
(E12.1b, ADR 0084; H-12, DOM-11, API-17, H-23, INV-1, INV-3).

Real private and public databases; the publication is made by the real publisher with the fakes
of `test_publisher_service.py` (bucket, purge, copy maker, archived files), suspended and resumed
through the service by the administrator, then handled as `publication.unpublish_suspended` and
`publication.republish` do.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.publication.events import PublicationResumed, PublicationSuspended
from kimoko.modules.publication.publisher import handlers
from kimoko.modules.publication.publisher.ending import PublicCopyCleared, clear_public_copy
from kimoko.modules.publication.publisher.rebuild import republish_publication
from kimoko.modules.publication.publisher.service import PublishError
from kimoko.modules.publication.services.lifecycle import PublicationLifecycleService
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.identity.test_me_api import ORG_B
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

REASON = "Signalement reçu, contenu à vérifier par la modération."
# Moved by a resumption on purpose (`public_zone.mark_republished`), left out of the comparison.
_MOVED = {"publication": ("updated_at",), "oai_record": ("datestamp",), "block": ("id",)}


async def _online(world: World, zone: Zone) -> UUID:
    await _page(world, _text(PUBLISHED_TEXT), recognized={0: PUBLISHED_TEXT})
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    return outcome.publication_id


def _service(world: World) -> PublicationLifecycleService:
    return PublicationLifecycleService(world.sessions)


def _admin(world: World) -> Any:
    return world.policy("sub-dan", "org_admin")


async def _suspend(world: World, zone: Zone, publication_id: UUID) -> PublicCopyCleared | None:
    await _service(world).suspend(_admin(world), publication_id, REASON)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        return await clear_public_copy(
            uow, zone.zone, organization_id=ORG_B, publication_id=publication_id
        )


async def _republish(world: World, zone: Zone, publication_id: UUID) -> bool:
    tools = _tools(await _archive(world))
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        return await republish_publication(uow, zone.zone, tools, ORG_B, publication_id)


async def _public_rows(zone: Zone) -> str:
    rows = []
    for table in PUB_TABLES:
        for (raw,) in await zone.sql(f"SELECT row_to_json(t)::text FROM pub.{table} t"):
            row = json.loads(raw)
            for column in _MOVED.get(table, ()):
                row.pop(column)
            rows.append(json.dumps(row, sort_keys=True))
    return "\n".join(sorted(rows))


async def _seals(world: World) -> list[Any]:
    return await world.sql(
        "SELECT id, state::text, number, sealed_hash, archival_file_id FROM app.page"
        " WHERE document_id = $1 ORDER BY number",
        world.document,
    )


async def _marks(world: World) -> list[Any]:
    return await world.sql("SELECT id, deleted_at FROM app.public_representation ORDER BY id")


async def test_a_suspension_empties_the_public_zone_and_keeps_the_private_records(
    world: World, zone: Zone
):
    publication_id = await _online(world, zone)
    prefix = f"{ORG_B}/{publication_id}/"
    assert await zone.bucket.list_keys(prefix)
    seals = await _seals(world)
    zone.purger.purged.clear()

    cleared = await _suspend(world, zone, publication_id)

    assert cleared is not None
    assert (cleared.state.value, cleared.marked_files) == ("suspended", 0)
    assert cleared.deleted_objects > 0
    for table in ("page", "search_entry"):
        rows = await zone.sql(
            f"SELECT count(*) FROM pub.{table} WHERE publication_id = $1", publication_id
        )
        assert rows[0][0] == 0, table
    ((active,),) = await zone.sql(
        "SELECT is_active FROM pub.publication WHERE id = $1", publication_id
    )
    assert active is False
    ((deleted, metadata),) = await zone.sql(
        "SELECT is_deleted, metadata_dc FROM pub.oai_record WHERE publication_id = $1",
        publication_id,
    )
    assert (deleted, metadata) == (True, None)
    assert await zone.bucket.list_keys(prefix) == []
    assert zone.purger.purged == [publication_id]
    marks = await _marks(world)
    assert marks
    assert all(r["deleted_at"] is None for r in marks)  # not an end: the records stay whole
    assert await _seals(world) == seals  # INV-1


async def test_a_resumption_makes_the_recorded_copy_again(world: World, zone: Zone):
    publication_id = await _online(world, zone)
    rows, objects = await _public_rows(zone), dict(zone.bucket.objects)
    ((datestamp_before,),) = await zone.sql(
        "SELECT datestamp FROM pub.oai_record WHERE publication_id = $1", publication_id
    )
    marks, seals = await _marks(world), await _seals(world)
    await _suspend(world, zone, publication_id)
    ((deleted_at,),) = await zone.sql(
        "SELECT datestamp FROM pub.oai_record WHERE publication_id = $1", publication_id
    )
    await _service(world).resume(_admin(world), publication_id)
    zone.purger.purged.clear()

    assert await _republish(world, zone, publication_id) is True

    assert await _public_rows(zone) == rows
    assert zone.bucket.objects == objects
    assert zone.purger.purged == [publication_id]
    ((deleted, datestamp),) = await zone.sql(
        "SELECT is_deleted, datestamp FROM pub.oai_record WHERE publication_id = $1",
        publication_id,
    )
    assert deleted is False
    # An incremental harvest that saw the deletion sees the record come back.
    assert datestamp >= deleted_at >= datestamp_before
    assert await _marks(world) == marks
    assert await _seals(world) == seals  # INV-1


async def test_suspending_and_resuming_twice_ends_in_the_same_copy(world: World, zone: Zone):
    publication_id = await _online(world, zone)
    rows, objects = await _public_rows(zone), dict(zone.bucket.objects)

    for _ in range(2):
        await _suspend(world, zone, publication_id)
        await _service(world).resume(_admin(world), publication_id)
        assert await _republish(world, zone, publication_id) is True
        assert await _republish(world, zone, publication_id) is True  # a replay: same copy

    assert await _public_rows(zone) == rows
    assert zone.bucket.objects == objects
    resumed = "SELECT 1 FROM app.publication_history WHERE event = 'RESUMED'"
    assert len(await world.sql(resumed)) == 2


async def test_a_late_suspension_job_leaves_a_resumed_copy_alone(world: World, zone: Zone):
    """The jobs follow the private state of the moment: the suspension job that runs after the
    resumption finds the publication `published` and keeps its copy."""
    publication_id = await _online(world, zone)
    await _service(world).suspend(_admin(world), publication_id, REASON)
    await _service(world).resume(_admin(world), publication_id)
    rows = await _public_rows(zone)

    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        late = await clear_public_copy(
            uow, zone.zone, organization_id=ORG_B, publication_id=publication_id
        )

    assert late is None
    assert await _public_rows(zone) == rows


@pytest.mark.parametrize("withdraw", [True, False])
async def test_a_publication_not_published_is_not_made_again(
    world: World, zone: Zone, withdraw: bool
):
    """Suspended again, or withdrawn while suspended: the republish job writes nothing."""
    publication_id = await _online(world, zone)
    await _suspend(world, zone, publication_id)
    if withdraw:
        await _service(world).withdraw(_admin(world), publication_id, REASON)
    dump, objects = await zone.dump(), dict(zone.bucket.objects)
    zone.purger.purged.clear()

    assert await _republish(world, zone, publication_id) is False

    assert await zone.dump() == dump
    assert zone.bucket.objects == objects
    assert zone.purger.purged == []


async def test_a_copy_that_can_no_longer_be_made_as_recorded_fails_visibly(
    world: World, zone: Zone
):
    """ADR 0073, decision 1: nothing is written, the job fails (`publisher rebuild` reports it)."""
    publication_id = await _online(world, zone)
    await _suspend(world, zone, publication_id)
    await _service(world).resume(_admin(world), publication_id)
    await _owner_sql(
        world.pg,
        ORG_B,
        "UPDATE app.public_representation SET sha256 = repeat('0', 64)"
        " WHERE id = (SELECT id FROM app.public_representation ORDER BY id LIMIT 1)",
    )
    dump, objects = await zone.dump(), dict(zone.bucket.objects)

    with pytest.raises(PublishError) as refused:
        await _republish(world, zone, publication_id)

    assert refused.value.code == "mismatch"
    assert await zone.dump() == dump
    assert zone.bucket.objects == objects


@pytest.mark.parametrize(
    ("handler", "event"),
    [
        (handlers.unpublish_suspended, PublicationSuspended),
        (handlers.republish, PublicationResumed),
    ],
)
async def test_the_handlers_refuse_to_run_outside_worker_publisher(handler: Any, event: Any):
    received: Any = type(
        "Received",
        (),
        {
            "organization_id": ORG_B,
            "resources": JobResources(sessions=None),  # type: ignore[arg-type]
            "event": event(publication_id=new_id(), request_id=new_id(), document_id=new_id()),
        },
    )()
    with pytest.raises(RuntimeError, match="worker-publisher"):
        await handler(None, received)
