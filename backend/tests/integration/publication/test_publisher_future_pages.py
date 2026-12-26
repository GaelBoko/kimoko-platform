# ruff: noqa: F811  (the fixtures are imported by name)
"""The publisher adds a future page to its publication online (E11.7b, ADR 0080; R15, H-03;
INV-3, INV-5, INV-9, INV-11, INV-12; ADR 0072 decision 8, ADR 0073).

Real private and public databases; the archived files, the copy maker, the bucket and the purge
are the fakes of the publication test (`test_publisher_service.py`). The request is published by
the publisher itself; a future page is archived in a later transaction, so after the campaign.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.publication.events import PublicationPageReady
from kimoko.modules.publication.publisher import handlers
from kimoko.modules.publication.publisher.future_pages import PageAdded, add_future_page
from kimoko.modules.publication.publisher.repositories import private_writes
from kimoko.modules.publication.publisher.service import PublishError
from tests.fixtures.identity import owner_connection
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C
from tests.integration.publication.test_future_pages import PASSING, check, owner_sql
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    WHOLE,
    World,
    world,
)
from tests.integration.publication.test_publisher_service import (  # noqa: F401
    FakeArchive,
    Zone,
    _archive,
    _page,
    _private_dump,
    _publish,
    _ready,
    _tools,
    zone,
)
from tests.integration.publication.test_rebuild import _public_rows, _rebuild, _wipe

pytestmark = pytest.mark.docker

CANARY = "canari-e117b-bloc-sacre-page-future"
FUTURE_TEXT = "texte de la page future"


async def _online(world: World, zone: Zone) -> tuple[UUID, UUID]:
    """A first page, published by the publisher: (request, publication)."""
    await _page(world, _text("première"), recognized={0: "première"})
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    return request_id, outcome.publication_id


async def _page_run(world: World, request_id: UUID, page_id: UUID, *, passed: bool = True) -> UUID:
    """A finished campaign of the future page, every active rule `passed` unless told otherwise
    (a blocking one is then `uncertain`)."""
    run_id = new_id()
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(
                "INSERT INTO app.publication_check_run (id, organization_id, request_id, page_id,"
                " started_at, finished_at, engine_version, overall_outcome)"
                " VALUES ($1, $2, $3, $4, clock_timestamp(), clock_timestamp(), '1.0.0',"
                " $5::text::app.check_outcome)",
                run_id, ORG_B, request_id, page_id, "passed" if passed else "uncertain",
            )  # fmt: skip
            policies = await conn.fetch(
                "SELECT id, code, version, severity::text AS severity FROM app.publication_policy"
                " WHERE organization_id IS NULL AND is_active"
            )
            for policy in policies:
                blocking = policy["severity"] == "blocking"
                await conn.execute(
                    "INSERT INTO app.publication_check_result (id, organization_id, run_id,"
                    " policy_id, policy_code, policy_version, target_type, target_id, outcome,"
                    " severity) VALUES ($1, $2, $3, $4, $5, $6, 'page', $7,"
                    " $8::text::app.check_outcome, $9::text::app.check_severity)",
                    new_id(), ORG_B, run_id, policy["id"], policy["code"], policy["version"],
                    page_id, "passed" if passed or not blocking else "uncertain",
                    policy["severity"],
                )  # fmt: skip
    finally:
        await conn.close()
    return run_id


async def _future(
    world: World, *blocks: dict[str, Any], corrects: UUID | None = None, **kw: Any
) -> tuple[UUID, list[UUID]]:
    """A page archived after the campaign; an erratum of `corrects` if given (P7)."""
    if corrects is None:
        return await _page(world, *blocks, **kw)
    page, block_ids = await world.page(*blocks, archived=False)
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(
                "UPDATE app.page SET corrects_page_id = $1 WHERE id = $2", corrects, page
            )
            await world._archive(conn, page)
    finally:
        await conn.close()
    return page, block_ids


async def _add(
    world: World,
    zone: Zone,
    request_id: UUID,
    publication_id: UUID,
    page_id: UUID,
    run_id: UUID,
    *,
    org: UUID = ORG_B,
    archive: FakeArchive | None = None,
) -> PageAdded | None:
    tools = _tools(archive or await _archive(world))
    async with UnitOfWork(world.sessions, DbScope.for_organization(org)) as uow:
        return await add_future_page(
            uow,
            zone.zone,
            tools,
            organization_id=org,
            request_id=request_id,
            publication_id=publication_id,
            page_id=page_id,
            run_id=run_id,
        )


async def _numbers(zone: Zone) -> list[int]:
    return [r["number"] for r in await zone.sql("SELECT number FROM pub.page ORDER BY number")]


async def _links(zone: Zone) -> dict[int, tuple[int | None, int | None]]:
    rows = await zone.sql("SELECT number, errata_page_number, corrects_page_number FROM pub.page")
    return {r["number"]: (r["errata_page_number"], r["corrects_page_number"]) for r in rows}


# --- The whole path ------------------------------------------------------------------------


async def test_a_future_page_whose_campaign_passed_is_added_online(world: World, zone: Zone):
    request_id, publication_id = await _online(world, zone)
    (first_row,) = await zone.sql("SELECT row_to_json(p)::text AS r FROM pub.page p")
    (before,) = await zone.sql(
        "SELECT p.updated_at, o.datestamp FROM pub.publication p"
        " JOIN pub.oai_record o ON o.publication_id = p.id"
    )
    zone.purger.purged.clear()
    future, _ = await _future(world, _text(FUTURE_TEXT), recognized={0: FUTURE_TEXT})
    (outcome,) = await check(world, PASSING)  # the real campaign of the future page (E11.7a)
    assert outcome.ready

    added = await _add(world, zone, request_id, publication_id, future, outcome.run_id)

    assert added is not None
    assert (added.publication_id, added.page_id, added.number) == (publication_id, future, 2)
    # pub: the page, its search entry, the count; the first page untouched
    assert await _numbers(zone) == [1, 2]
    (publication,) = await zone.sql(
        "SELECT p.public_page_count, p.updated_at, p.published_at, o.datestamp, o.is_deleted"
        " FROM pub.publication p JOIN pub.oai_record o ON o.publication_id = p.id"
    )
    assert publication["public_page_count"] == 2
    assert publication["updated_at"] > before["updated_at"]
    assert publication["datestamp"] > before["datestamp"]
    assert not publication["is_deleted"]
    assert len(await zone.sql("SELECT 1 FROM pub.search_entry")) == 2
    assert FUTURE_TEXT in await zone.dump()
    (still,) = await zone.sql("SELECT row_to_json(p)::text AS r FROM pub.page p WHERE number = 1")
    assert still["r"] == first_row["r"]
    # private: the rows, the history, the journal
    pages = await world.sql(
        "SELECT id, source_page_id, public_number FROM app.publication_page ORDER BY public_number"
    )
    assert [(p["source_page_id"], p["public_number"]) for p in pages][1] == (future, 2)
    (pub_page,) = await zone.sql("SELECT id FROM pub.page WHERE number = 2")
    assert pages[1]["id"] == pub_page["id"]
    (history,) = await world.sql(
        "SELECT publication_id, request_id, actor_id, details FROM app.publication_history"
        " WHERE event = 'PAGE_ADDED'"
    )
    assert (history["publication_id"], history["request_id"], history["actor_id"]) == (
        publication_id,
        request_id,
        None,
    )
    details = json.loads(history["details"])
    assert details["page_id"] == str(future)
    assert details["run_id"] == str(outcome.run_id)
    assert (details["number"], details["is_full_page"]) == (2, True)
    (journal,) = await world.sql(
        "SELECT actor_system, object_type, object_id, details FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_PAGE_ADDED'"
    )
    assert (journal["actor_system"], journal["object_type"], journal["object_id"]) == (
        "system:publisher",
        "publication",
        publication_id,
    )
    assert FUTURE_TEXT not in journal["details"]  # DB-17
    assert zone.purger.purged == [publication_id]
    states = await world.sql("SELECT state::text AS s FROM app.publication_request")
    assert [r["s"] for r in states] == ["published"]


async def test_the_handler_refuses_to_run_outside_worker_publisher(world: World, zone: Zone):
    request_id, publication_id = await _online(world, zone)
    future, _ = await _future(world, _text(FUTURE_TEXT))
    run_id = await _page_run(world, request_id, future)
    event = PublicationPageReady(
        request_id=request_id,
        publication_id=publication_id,
        document_id=world.document,
        page_id=future,
        run_id=run_id,
    )
    with pytest.raises(RuntimeError, match="worker-publisher"):
        await handlers.add_page(None, _received(event, None))  # type: ignore[arg-type]
    assert await _numbers(zone) == [1]


def _received(event: PublicationPageReady, public_zone: object) -> Any:
    return type(
        "Received",
        (),
        {
            "organization_id": ORG_B,
            "resources": JobResources(sessions=None, public_zone=public_zone),  # type: ignore[arg-type]
            "event": event,
        },
    )()


# --- Replays -------------------------------------------------------------------------------


async def test_a_replay_after_success_does_nothing(world: World, zone: Zone):
    request_id, publication_id = await _online(world, zone)
    future, _ = await _future(world, _text(FUTURE_TEXT))
    run_id = await _page_run(world, request_id, future)
    assert await _add(world, zone, request_id, publication_id, future, run_id) is not None
    pub, bucket, private = await zone.dump(), dict(zone.bucket.objects), await _private_dump(world)

    assert await _add(world, zone, request_id, publication_id, future, run_id) is None

    assert await zone.dump() == pub
    assert zone.bucket.objects == bucket
    assert await _private_dump(world) == private


async def test_a_replay_after_a_private_rollback_takes_the_pub_page_again(
    world: World, zone: Zone, monkeypatch: pytest.MonkeyPatch
):
    """ADR 0072 decision 1: `pub` was written, the private transaction rolled back; the replay
    writes the same row and the same keys, never a second page."""
    request_id, publication_id = await _online(world, zone)
    future, _ = await _future(world, _text(FUTURE_TEXT))
    run_id = await _page_run(world, request_id, future)
    real = private_writes.insert_page

    async def failing(*args: Any, **kwargs: Any) -> int:
        raise RuntimeError("private transaction lost")

    monkeypatch.setattr(private_writes, "insert_page", failing)
    with pytest.raises(RuntimeError):
        await _add(world, zone, request_id, publication_id, future, run_id)
    assert len(await world.sql("SELECT 1 FROM app.publication_page")) == 1
    (orphan,) = await zone.sql("SELECT id FROM pub.page WHERE number = 2")
    keys = set(zone.bucket.objects)

    monkeypatch.setattr(private_writes, "insert_page", real)
    assert await _add(world, zone, request_id, publication_id, future, run_id) is not None

    (row,) = await world.sql(
        "SELECT id FROM app.publication_page WHERE source_page_id = $1", future
    )
    assert row["id"] == orphan["id"]
    assert await _numbers(zone) == [1, 2]
    assert set(zone.bucket.objects) == keys  # content addressed: the same keys


# --- What is not added ---------------------------------------------------------------------


async def test_the_event_of_an_older_campaign_of_the_page_is_left_alone(world: World, zone: Zone):
    request_id, publication_id = await _online(world, zone)
    future, _ = await _future(world, _text(FUTURE_TEXT))
    older = await _page_run(world, request_id, future)
    await _page_run(world, request_id, future)
    before = await zone.dump()

    assert await _add(world, zone, request_id, publication_id, future, older) is None

    assert await zone.dump() == before


async def test_inv11_a_page_campaign_that_is_not_ready_refuses(world: World, zone: Zone):
    request_id, publication_id = await _online(world, zone)
    future, _ = await _future(world, _text(FUTURE_TEXT))
    run_id = await _page_run(world, request_id, future, passed=False)
    before, keys = await zone.dump(), set(zone.bucket.objects)

    with pytest.raises(PublishError) as refused:
        await _add(world, zone, request_id, publication_id, future, run_id)

    assert refused.value.code == "checks_not_ready"
    assert await zone.dump() == before
    assert set(zone.bucket.objects) == keys


@pytest.mark.parametrize("change", ["author", "organisation", "suspended"])
async def test_a_choice_changed_since_the_campaign_adds_nothing(
    world: World, zone: Zone, change: str
):
    """H-03 checked again: the author or the organisation turned the future pages off, or the
    publication is suspended, between the campaign and the job."""
    request_id, publication_id = await _online(world, zone)
    future, _ = await _future(world, _text(FUTURE_TEXT))
    run_id = await _page_run(world, request_id, future)
    if change == "author":
        await owner_sql(
            world,
            "UPDATE app.publication_request SET include_future_pages = false WHERE id = $1",
            request_id,
        )
    elif change == "organisation":
        await owner_sql(
            world,
            "UPDATE app.organization SET settings = $1::jsonb WHERE id = $2",
            '{"publication.auto_publish_future_pages": false}',
            ORG_B,
        )
    else:
        await owner_sql(
            world, "UPDATE app.publication SET state = 'suspended' WHERE id = $1", publication_id
        )
    before = await zone.dump()

    assert await _add(world, zone, request_id, publication_id, future, run_id) is None

    assert await zone.dump() == before
    assert not await world.sql("SELECT 1 FROM app.publication_history WHERE event = 'PAGE_ADDED'")


async def test_another_organisation_reaches_nothing(world: World, zone: Zone):
    """INV-5: the request is not visible from another organisation."""
    request_id, publication_id = await _online(world, zone)
    future, _ = await _future(world, _text(FUTURE_TEXT))
    run_id = await _page_run(world, request_id, future)
    before = await zone.dump()

    assert await _add(world, zone, request_id, publication_id, future, run_id, org=ORG_C) is None

    assert await zone.dump() == before


async def test_canary_inv12_a_sacred_block_of_a_future_page_is_nowhere_public(
    world: World, zone: Zone
):
    """INV-12, INV-3: the scope of the request is resolved again; a sacred block is left out of
    the copy even when the campaign of the page passed."""
    request_id, publication_id = await _online(world, zone)
    future, (_kept, sacred) = await _future(
        world,
        _text(FUTURE_TEXT),
        _text(CANARY, sensitivity="sacred"),
        recognized={0: FUTURE_TEXT, 1: CANARY},
    )
    run_id = await _page_run(world, request_id, future)

    added = await _add(world, zone, request_id, publication_id, future, run_id)

    assert added is not None
    dump = await zone.dump()
    assert FUTURE_TEXT in dump
    assert CANARY not in dump
    assert str(sacred) not in dump
    assert all(CANARY.encode() not in data for data in zone.bucket.objects.values())
    assert CANARY not in await _private_dump(world)
    (page,) = await world.sql(
        "SELECT included_block_ids, is_full_page FROM app.publication_page"
        " WHERE source_page_id = $1",
        future,
    )
    assert not page["is_full_page"]
    assert sacred not in page["included_block_ids"]
    journal = await world.sql("SELECT details::text FROM app.audit_log")
    assert all(CANARY not in row[0] for row in journal)


# --- Errata and the rebuild ----------------------------------------------------------------


async def test_errata_links_both_ways_and_a_rebuild_writes_the_same_rows(world: World, zone: Zone):
    """ADR 0072 decision 8 and ADR 0073: an erratum of a published page links both pages; an
    erratum published before the page it corrects links it once that page is added; then
    `publisher rebuild` makes exactly the same public zone (no `mismatch`)."""
    request_id, publication_id = await _online(world, zone)
    (first,) = await world.sql("SELECT source_page_id FROM app.publication_page")
    erratum, _ = await _future(
        world, _text("erratum de la page 1"), corrects=first["source_page_id"]
    )
    await _add(
        world,
        zone,
        request_id,
        publication_id,
        erratum,
        await _page_run(world, request_id, erratum),
    )
    assert await _links(zone) == {1: (2, None), 2: (None, 1)}

    late, _ = await _future(world, _text("page bloquee puis ajoutee"))  # number 3, not yet online
    late_erratum, _ = await _future(world, _text("erratum de la page 3"), corrects=late)
    run = await _page_run(world, request_id, late_erratum)
    await _add(world, zone, request_id, publication_id, late_erratum, run)
    assert await _links(zone) == {1: (2, None), 2: (None, 1), 4: (None, None)}  # INV-9

    await _add(
        world, zone, request_id, publication_id, late, await _page_run(world, request_id, late)
    )
    assert await _links(zone) == {1: (2, None), 2: (None, 1), 3: (4, None), 4: (None, 3)}
    (publication,) = await zone.sql("SELECT public_page_count FROM pub.publication")
    assert publication["public_page_count"] == 4

    rows, bucket = await _public_rows(zone), dict(zone.bucket.objects)
    await _wipe(zone)
    report = await _rebuild(world, zone)

    assert report.complete
    assert report.rebuilt == [publication_id]
    assert _without_dates(await _public_rows(zone)) == _without_dates(rows)
    assert zone.bucket.objects == bucket


def _without_dates(dump: str) -> list[str]:
    """`updated_at` and the OAI datestamp move with each write; the rest must be the same."""
    rows = []
    for line in dump.splitlines():
        row = json.loads(line)
        row.pop("updated_at", None)
        row.pop("datestamp", None)
        rows.append(json.dumps(row, sort_keys=True))
    return sorted(rows)


# --- The publisher lock --------------------------------------------------------------------


async def test_a_page_waits_while_the_public_zone_is_rebuilt(world: World, zone: Zone):
    request_id, publication_id = await _online(world, zone)
    future, _ = await _future(world, _text(FUTURE_TEXT))
    run_id = await _page_run(world, request_id, future)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as held:
        await private_writes.lock_publisher(held.session, ORG_B, exclusive=True)
        adding = asyncio.ensure_future(
            _add(world, zone, request_id, publication_id, future, run_id)
        )
        await asyncio.sleep(1.0)
        assert not adding.done()  # waits for the rebuild's lock
        assert await _numbers(zone) == [1]
    assert await asyncio.wait_for(adding, 30) is not None
