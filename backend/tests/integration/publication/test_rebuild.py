# ruff: noqa: F811, S608  (the fixtures are imported by name; constant SQL of the test)
"""`publisher rebuild` (E11.3c; ADR 0003, ADR 0073; H-23, INV-3, INV-5, INV-9).

The public zone of an organisation is made again from the private zone alone. Real private and
public databases; the archived files, the copy maker, the bucket and the purge are the fakes of
the publication test (`test_publisher_service.py`), deterministic as the real rendering is.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import UUID

import asyncpg
import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.modules.publication.publisher.rebuild import RebuildReport, rebuild_organization
from kimoko.modules.publication.publisher.repositories import private_writes
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    WHOLE,
    World,
    _block_item,
    world,
)
from tests.integration.publication.test_publisher_service import (  # noqa: F401
    CANARY,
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

OTHER_ORG = UUID("0193a1b2-0000-7000-8000-00000000e113")


async def _public_rows(zone: Zone) -> str:
    """Every row of `pub`, the ids of the blocks left out: they are new at each write (ADR 0071)."""
    rows = []
    for table in PUB_TABLES:
        for (raw,) in await zone.sql(f"SELECT row_to_json(t)::text FROM pub.{table} t"):
            row = json.loads(raw)
            if table == "block":
                row.pop("id")
            rows.append(json.dumps(row, sort_keys=True))
    return "\n".join(sorted(rows))


async def _wipe(zone: Zone) -> None:
    """The public zone lost (a restore, a leak): `pub` emptied, the bucket emptied."""
    conn = await asyncpg.connect(zone.pg.dsn("app_owner", "kimoko_public"))
    try:
        await conn.execute(
            "TRUNCATE pub.search_entry, pub.block, pub.page, pub.oai_record,"
            " pub.publication, pub.organization CASCADE"
        )
    finally:
        await conn.close()
    zone.bucket.objects.clear()


async def _rebuild(world: World, zone: Zone) -> RebuildReport:
    return await rebuild_organization(
        world.sessions, zone.zone, _tools(await _archive(world)), ORG_B
    )


async def _published(world: World, zone: Zone, *blocks: Any, **kw: Any) -> UUID:
    await _page(world, *blocks, **kw)
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    return outcome.publication_id


async def _active(zone: Zone) -> set[UUID]:
    return {r["id"] for r in await zone.sql("SELECT id FROM pub.publication WHERE is_active")}


# --- The public zone is made again ---------------------------------------------------------


async def test_a_wiped_public_zone_is_rebuilt_exactly_from_the_private_zone(
    world: World, zone: Zone
):
    _, (_, excluded) = await _page(
        world, _text(PUBLISHED_TEXT), _text(CANARY), recognized={0: PUBLISHED_TEXT, 1: CANARY}
    )
    await _page(world, _text("page entiere"), recognized={0: "page entiere"})
    request_id, run_id = await _ready(world, (WHOLE, _block_item(excluded, excluded=True)))
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    before_rows, before_bucket = await _public_rows(zone), dict(zone.bucket.objects)
    await _wipe(zone)
    zone.purger.purged.clear()

    report = await _rebuild(world, zone)

    assert report.rebuilt == [outcome.publication_id]
    assert (report.withdrawn, report.refused, report.deleted_objects) == ([], {}, 0)
    assert report.complete
    assert await _public_rows(zone) == before_rows
    assert zone.bucket.objects == before_bucket
    assert zone.purger.purged == [outcome.publication_id]
    (journal,) = await world.sql(
        "SELECT actor_system, object_type, object_id, details FROM app.audit_log"
        " WHERE operation = 'PUBLIC_ZONE_REBUILT'"
    )
    assert (journal["actor_system"], journal["object_type"], journal["object_id"]) == (
        "system:publisher",
        "organization",
        ORG_B,
    )
    details = json.loads(journal["details"])
    assert details == {"rebuilt": 1, "withdrawn": 0, "refused": 0, "deleted_objects": 0}


async def test_a_second_rebuild_changes_nothing(world: World, zone: Zone):
    await _published(world, zone, _text("un"), recognized={0: "un"})
    await _rebuild(world, zone)
    rows, bucket = await _public_rows(zone), dict(zone.bucket.objects)

    report = await _rebuild(world, zone)

    assert report.complete
    assert (report.withdrawn, report.deleted_objects) == ([], 0)
    assert await _public_rows(zone) == rows
    assert zone.bucket.objects == bucket
    assert (
        len(await world.sql("SELECT 1 FROM app.audit_log WHERE operation = 'PUBLIC_ZONE_REBUILT'"))
        == 2
    )


async def test_canary_an_excluded_block_is_nowhere_after_a_rebuild(world: World, zone: Zone):
    """INV-3, INV-9: the rebuild reads the recorded blocks, never the whole page again."""
    _, (_, excluded) = await _page(
        world, _text(PUBLISHED_TEXT), _text(CANARY), recognized={0: PUBLISHED_TEXT, 1: CANARY}
    )
    request_id, run_id = await _ready(world, (WHOLE, _block_item(excluded, excluded=True)))
    await _publish(world, zone, request_id, run_id)
    await _wipe(zone)

    await _rebuild(world, zone)

    dump = await zone.dump()
    assert PUBLISHED_TEXT in dump
    assert CANARY not in dump
    assert str(excluded) not in dump
    assert all(CANARY.encode() not in data for data in zone.bucket.objects.values())
    journal = await world.sql("SELECT details::text FROM app.audit_log")
    assert all(CANARY not in row[0] for row in journal)


# --- What is no longer published leaves ----------------------------------------------------


async def test_an_orphan_publication_and_stray_objects_leave_other_organisations_stay(
    world: World, zone: Zone, monkeypatch: pytest.MonkeyPatch
):
    await _page(world, _text("un"))
    request_id, run_id = await _ready(world)

    async def failing(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("private transaction lost")

    monkeypatch.setattr(private_writes, "insert_publication", failing)
    with pytest.raises(RuntimeError):
        await _publish(world, zone, request_id, run_id)
    (orphan,) = await _active(zone)  # written in `pub`, never recorded privately
    orphan_keys = set(zone.bucket.objects)
    zone.bucket.objects[f"{ORG_B}/stray/public_copy/{'0' * 64}.pdf"] = b"stray"
    other_key = f"{OTHER_ORG}/{new_id()}/{new_id()}/public_copy/{'1' * 64}.pdf"
    zone.bucket.objects[other_key] = b"other"
    other_publication = new_id()
    conn = await asyncpg.connect(zone.pg.dsn("app_owner", "kimoko_public"))
    try:
        await conn.execute(
            "INSERT INTO pub.organization (id, slug, name) VALUES ($1, 'org-e113c', 'Autre')",
            OTHER_ORG,
        )
        await conn.execute(
            "INSERT INTO pub.publication (id, organization_id, slug, title, published_at,"
            " download_terms, public_page_count) VALUES ($1, $2, 'autre', 'Autre', now(),"
            " 'none', 0)",
            other_publication,
            OTHER_ORG,
        )
    finally:
        await conn.close()

    report = await _rebuild(world, zone)

    assert report.withdrawn == [orphan]
    assert report.deleted_objects == len(orphan_keys) + 1
    assert report.complete
    assert await _active(zone) == {other_publication}  # INV-5: the other organisation stays
    assert not await zone.sql("SELECT 1 FROM pub.page WHERE publication_id = $1", orphan)
    (oai,) = await zone.sql(
        "SELECT is_deleted FROM pub.oai_record WHERE publication_id = $1", orphan
    )
    assert oai["is_deleted"]  # H-23: the deletion is harvested
    assert set(zone.bucket.objects) == {other_key}
    assert orphan in zone.purger.purged


@pytest.mark.parametrize("state", ["suspended", "withdrawn"])
async def test_a_publication_no_longer_published_is_not_rebuilt_and_leaves_pub(
    world: World, zone: Zone, state: str
):
    """ADR 0073, decision 2: a suspended publication is absent from the public zone."""
    publication_id = await _published(world, zone, _text("un"))
    ended = "now()" if state == "withdrawn" else "NULL"
    await _owner_sql(
        world.pg,
        ORG_B,
        f"UPDATE app.publication SET state = '{state}', ended_at = {ended} WHERE id = $1",
        publication_id,
    )

    report = await _rebuild(world, zone)

    assert report.rebuilt == []
    assert report.withdrawn == [publication_id]
    assert await _active(zone) == set()
    assert not await zone.sql("SELECT 1 FROM pub.page")
    assert zone.bucket.objects == {}


# --- What cannot be made again stays as it was ---------------------------------------------


async def test_a_copy_that_differs_from_the_recorded_one_is_not_written(world: World, zone: Zone):
    """ADR 0073, decision 1: a file made again with another hash leaves `pub` as it is."""
    publication_id = await _published(world, zone, _text("un"), recognized={0: "un"})
    await _owner_sql(
        world.pg,
        ORG_B,
        "UPDATE app.public_representation SET sha256 = repeat('0', 64)"
        " WHERE id = (SELECT id FROM app.public_representation ORDER BY id LIMIT 1)",
    )
    rows, bucket = await _public_rows(zone), dict(zone.bucket.objects)

    report = await _rebuild(world, zone)

    assert report.refused == {publication_id: "mismatch"}
    assert not report.complete
    assert report.rebuilt == []
    assert report.withdrawn == []  # still published privately: never withdrawn by the rebuild
    assert await _public_rows(zone) == rows
    assert zone.bucket.objects == bucket  # its recorded keys are kept


# --- The publisher lock --------------------------------------------------------------------


async def test_a_publication_waits_while_the_public_zone_is_rebuilt(world: World, zone: Zone):
    await _page(world, _text("un"))
    request_id, run_id = await _ready(world)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as held:
        await private_writes.lock_publisher(held.session, ORG_B, exclusive=True)
        publishing = asyncio.ensure_future(_publish(world, zone, request_id, run_id))
        await asyncio.sleep(1.0)
        assert not publishing.done()  # waits for the rebuild's lock
        assert await zone.dump() == ""
    outcome = await asyncio.wait_for(publishing, 30)
    assert outcome is not None
