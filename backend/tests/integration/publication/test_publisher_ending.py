# ruff: noqa: F811  (the fixtures are imported by name)
"""The public copy of a publication withdrawn, expired or suspended is deleted by the publisher
(E12.1a, ADR 0083; H-23, API-17, INV-1, INV-3).

Real private and public databases; the publication is made by the real publisher with the fakes
of `test_publisher_service.py` (bucket, purge, copy maker), then withdrawn through the service.
The real bucket and the public API are exercised by `tests/security/test_canary_leak.py`.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.publication.events import PublicationExpired, PublicationWithdrawn
from kimoko.modules.publication.publisher import handlers
from kimoko.modules.publication.publisher.ending import PublicCopyCleared, clear_public_copy
from kimoko.modules.publication.services.lifecycle import PublicationLifecycleService
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_future_pages import owner_sql
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_service import (  # noqa: F401
    PUBLISHED_TEXT,
    Zone,
    _page,
    _publish,
    _ready,
    zone,
)

pytestmark = pytest.mark.docker

REASON = "Retrait demandé, la famille souhaite revoir le texte."


async def _online(world: World, zone: Zone) -> tuple[UUID, UUID]:
    """A publication made by the publisher: (publication, request)."""
    await _page(world, _text(PUBLISHED_TEXT), recognized={0: PUBLISHED_TEXT})
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    return outcome.publication_id, request_id


async def _clear(world: World, zone: Zone, publication_id: UUID) -> PublicCopyCleared | None:
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        return await clear_public_copy(
            uow, zone.zone, organization_id=ORG_B, publication_id=publication_id
        )


async def _count(zone: Zone, table: str, publication_id: UUID) -> int:
    if table == "block":
        rows = await zone.sql(
            "SELECT count(*) FROM pub.block b JOIN pub.page p ON p.id = b.page_id"
            " WHERE p.publication_id = $1",
            publication_id,
        )
    else:
        rows = await zone.sql(
            f"SELECT count(*) FROM pub.{table} WHERE publication_id = $1",  # noqa: S608
            publication_id,
        )
    return int(rows[0][0])


async def _seals(world: World) -> list[Any]:
    return await world.sql(
        "SELECT id, state::text, number, sealed_hash, archival_file_id FROM app.page"
        " WHERE document_id = $1 ORDER BY number",
        world.document,
    )


async def test_a_withdrawn_publication_leaves_nothing_public_and_the_archive_intact(
    world: World, zone: Zone
):
    publication_id, _ = await _online(world, zone)
    prefix = f"{ORG_B}/{publication_id}/"
    assert await zone.bucket.list_keys(prefix)
    assert await _count(zone, "search_entry", publication_id) > 0
    other = f"{ORG_B}/{new_id()}/page/public_copy/{'a' * 64}.pdf"  # another publication's file
    zone.bucket.objects[other] = b"other"
    seals = await _seals(world)
    await PublicationLifecycleService(world.sessions).withdraw(
        world.policy(), publication_id, REASON
    )
    zone.purger.purged.clear()

    cleared = await _clear(world, zone, publication_id)

    assert cleared is not None
    assert cleared.state.value == "withdrawn"
    assert cleared.deleted_objects > 0
    assert cleared.marked_files > 0
    for table in ("page", "block", "search_entry"):
        assert await _count(zone, table, publication_id) == 0, table
    ((active, count),) = await zone.sql(
        "SELECT is_active, public_page_count FROM pub.publication WHERE id = $1", publication_id
    )
    assert (active, count) == (False, 0)
    ((deleted, metadata),) = await zone.sql(
        "SELECT is_deleted, metadata_dc FROM pub.oai_record WHERE publication_id = $1",
        publication_id,
    )
    assert (deleted, metadata) == (True, None)
    assert await zone.bucket.list_keys(prefix) == []
    assert zone.bucket.objects == {other: b"other"}  # the other publication's file is kept
    assert zone.purger.purged == [publication_id]
    left = await world.sql(
        "SELECT r.deleted_at FROM app.public_representation r"
        " JOIN app.publication_page p ON p.id = r.publication_page_id"
        " WHERE p.publication_id = $1",
        publication_id,
    )
    assert left
    assert all(r["deleted_at"] is not None for r in left)  # H-23: the records stay, marked
    assert len(await world.sql("SELECT 1 FROM app.publication_page")) > 0
    assert await _seals(world) == seals  # INV-1: the archived pages are untouched


async def test_a_replay_changes_nothing(world: World, zone: Zone):
    publication_id, _ = await _online(world, zone)
    await PublicationLifecycleService(world.sessions).withdraw(
        world.policy(), publication_id, REASON
    )
    await _clear(world, zone, publication_id)
    marks = await world.sql("SELECT id, deleted_at FROM app.public_representation ORDER BY id")

    again = await _clear(world, zone, publication_id)

    assert again is not None
    assert (again.deleted_objects, again.marked_files) == (0, 0)
    for table in ("page", "block", "search_entry"):
        assert await _count(zone, table, publication_id) == 0, table
    assert await zone.bucket.list_keys(f"{ORG_B}/{publication_id}/") == []
    assert (
        await world.sql("SELECT id, deleted_at FROM app.public_representation ORDER BY id") == marks
    )


async def test_a_published_publication_keeps_its_copy(world: World, zone: Zone):
    publication_id, _ = await _online(world, zone)
    dump, objects = await zone.dump(), dict(zone.bucket.objects)
    zone.purger.purged.clear()

    assert await _clear(world, zone, publication_id) is None
    assert await _clear(world, zone, new_id()) is None  # unknown: nothing

    assert await zone.dump() == dump
    assert zone.bucket.objects == objects
    assert zone.purger.purged == []


async def test_a_suspended_publication_leaves_the_public_zone_but_its_records_are_kept(
    world: World, zone: Zone
):
    publication_id, request_id = await _online(world, zone)
    await owner_sql(
        world, "UPDATE app.publication SET state = 'suspended' WHERE id = $1", publication_id
    )
    await owner_sql(
        world, "UPDATE app.publication_request SET state = 'suspended' WHERE id = $1", request_id
    )

    cleared = await _clear(world, zone, publication_id)

    assert cleared is not None
    assert (cleared.state.value, cleared.marked_files) == ("suspended", 0)
    assert await zone.bucket.list_keys(f"{ORG_B}/{publication_id}/") == []
    assert await _count(zone, "page", publication_id) == 0
    marks = await world.sql("SELECT deleted_at FROM app.public_representation")
    assert marks
    assert all(r["deleted_at"] is None for r in marks)  # a resumption makes the copy again


@pytest.mark.parametrize(
    ("handler", "event"),
    [
        (handlers.unpublish, PublicationWithdrawn),
        (handlers.unpublish_expired, PublicationExpired),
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
