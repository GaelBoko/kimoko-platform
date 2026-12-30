# ruff: noqa: F811  (the fixtures are imported by name)
"""A withdrawn page shows its notice in every publication online (E12.4b2, ADR 0090; H-02,
INV-1, INV-2, INV-3, INV-6, INV-8, INV-9; ADR 0073, ADR 0087).

Real private and public databases; the publication is made by the real publisher with the fakes of
`test_publisher_service.py`. The withdrawal is written as `PageWithdrawalService` leaves it
(executed request, page `withdrawn`), then the body of `publication.on_page_withdrawn` is called
with the event as the outbox would hand it over.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.archiving.api import PageWithdrawn
from kimoko.modules.publication.publisher import handlers
from tests.fixtures.identity import owner_connection
from tests.fixtures.withdrawals import withdraw_page
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_future_pages import (
    _future,
    _links,
    _numbers,
    _without_dates,
)
from tests.integration.publication.test_publisher_service import (  # noqa: F401
    Zone,
    _page,
    _private_dump,
    _publish,
    _ready,
    zone,
)
from tests.integration.publication.test_publisher_suspension import (
    _admin,
    _republish,
    _seals,
    _service,
    _suspend,
)
from tests.integration.publication.test_rebuild import _public_rows, _rebuild, _wipe

pytestmark = pytest.mark.docker

KEPT_TEXT = "texte de la page qui reste en ligne"
GONE_TEXT = "canari-e124b2-texte-de-la-page-retiree"
NOTICE = "Page retirée le 28/12/2026 — motif : données personnelles."


async def _online(world: World, zone: Zone, *pages: str) -> tuple[UUID, list[UUID]]:
    """Archived pages of these texts published together: (publication, pages)."""
    page_ids = [(await _page(world, _text(text), recognized={0: text}))[0] for text in pages]
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    return outcome.publication_id, page_ids


async def _withdraw(world: World, page_id: UUID) -> UUID:
    """What the second approval leaves (ADR 0089): an executed request, the page `withdrawn`."""
    people = world.people
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            return await withdraw_page(
                conn,
                page_id,
                reason_code="personal_data",
                reason_text="Une personne demande l'effacement.",
                public_notice=NOTICE,
                requested_by=people["sub-ben"],
                approved_by_admin=people["sub-dan"],
                approved_by_archivist=people["sub-cleo"],
            )
    finally:
        await conn.close()


def _received(page_id: UUID, withdrawal_id: UUID, zone: Zone | None, document: UUID) -> Any:
    event = PageWithdrawn(
        page_id=page_id,
        document_id=document,
        withdrawal_id=withdrawal_id,
        reason_code="personal_data",
        crypto_shred=False,
    )
    return type(
        "Received",
        (),
        {
            "organization_id": ORG_B,
            "resources": JobResources(
                sessions=None,  # type: ignore[arg-type]
                public_zone=None if zone is None else zone.zone,
            ),
            "event": event,
        },
    )()


async def _handle(world: World, zone: Zone, page_id: UUID, withdrawal_id: UUID) -> None:
    received = _received(page_id, withdrawal_id, zone, world.document)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await handlers.on_page_withdrawn(uow, received)


async def _withdrawn(world: World, zone: Zone, page_id: UUID) -> UUID:
    withdrawal_id = await _withdraw(world, page_id)
    await _handle(world, zone, page_id, withdrawal_id)
    return withdrawal_id


async def _cited(world: World, cited: UUID, text: str) -> UUID:
    """An archived page whose only block cites the archived page `cited` as its only source."""
    page, (block,) = await world.page(_text(text), archived=False)
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            code = await conn.fetchval("SELECT code FROM app.source_type ORDER BY code LIMIT 1")
            source = new_id()
            await conn.execute(
                "INSERT INTO app.source (id, organization_id, source_type_code, reference_text,"
                " archived_page_id, created_by) VALUES ($1, $2, $3, 'Page citée', $4, $5)",
                source, ORG_B, code, cited, world.people["sub-ben"],
            )  # fmt: skip
            await conn.execute(
                "INSERT INTO app.block_source (block_id, source_id, organization_id)"
                " VALUES ($1, $2, $3)",
                block, source, ORG_B,
            )  # fmt: skip
            await world._archive(conn, page)
    finally:
        await conn.close()
    return page


async def _unsourced(zone: Zone) -> dict[int, list[bool]]:
    rows = await zone.sql(
        "SELECT p.number, b.is_unsourced FROM pub.block b JOIN pub.page p ON p.id = b.page_id"
        " ORDER BY p.number, b.position"
    )
    found: dict[int, list[bool]] = {}
    for row in rows:
        found.setdefault(row["number"], []).append(row["is_unsourced"])
    return found


# --- The whole path ------------------------------------------------------------------------


async def test_a_withdrawn_page_becomes_its_notice_at_the_same_number(world: World, zone: Zone):
    publication_id, (_kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    ((gone_pub,),) = await world.sql(
        "SELECT id FROM app.publication_page WHERE source_page_id = $1", gone
    )
    assert await zone.bucket.list_keys(f"{ORG_B}/{publication_id}/{gone_pub}/")
    ((datestamp_before,),) = await zone.sql("SELECT datestamp FROM pub.oai_record")
    seals = await _seals(world)
    zone.purger.purged.clear()

    withdrawal_id = await _withdrawn(world, zone, gone)

    # Public: number 2 stays, as the notice only (no title, file, block nor search entry).
    assert await _numbers(zone) == [1, 2]
    ((notice,),) = await zone.sql("SELECT row_to_json(p)::text FROM pub.page p WHERE number = 2")
    assert NOTICE in notice
    assert '"is_withdrawn_notice":true' in notice
    for column in ("title", "public_copy_key", "thumbnail_key", "public_sha256"):
        assert f'"{column}":null' in notice
    assert await zone.sql("SELECT 1 FROM pub.block WHERE page_id = $1", gone_pub) == []
    assert await zone.sql("SELECT 1 FROM pub.search_entry WHERE page_id = $1", gone_pub) == []
    ((count,),) = await zone.sql("SELECT public_page_count FROM pub.publication")
    assert count == 1  # a notice is not a page of the copy
    ((datestamp_after,),) = await zone.sql("SELECT datestamp FROM pub.oai_record")
    assert datestamp_after > datestamp_before
    assert await zone.bucket.list_keys(f"{ORG_B}/{publication_id}/{gone_pub}/") == []
    dump = await zone.dump()
    assert GONE_TEXT not in dump
    assert KEPT_TEXT in dump
    assert all(GONE_TEXT.encode() not in data for data in zone.bucket.objects.values())
    assert zone.purger.purged == [publication_id]

    # Private: the page of the publication is withdrawn; the history and the journal carry
    # identifiers and the cause, never the notice, the reason nor the text (INV-6).
    ((withdrawn_at,),) = await world.sql(
        "SELECT withdrawn_at FROM app.publication_page WHERE id = $1", gone_pub
    )
    assert withdrawn_at is not None
    ((details,),) = await world.sql(
        "SELECT details::text FROM app.publication_history WHERE event = 'PAGE_REMOVED'"
    )
    assert '"page_withdrawn"' in details
    assert str(withdrawal_id) in details
    journal = await world.sql(
        "SELECT actor_system, details::text FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_PAGE_REMOVED'"
    )
    assert len(journal) == 1
    assert journal[0]["actor_system"] == "system:page-withdrawal"
    for text in (NOTICE, GONE_TEXT, "effacement"):
        assert text not in journal[0]["details"]
        assert text not in details

    # INV-1 and INV-2: only the state of the archived page changed, its number stays.
    after = await _seals(world)
    assert len(after) == len(seals)
    assert [row["number"] for row in after] == [row["number"] for row in seals]


async def test_a_replay_changes_nothing(world: World, zone: Zone):
    _publication_id, (_kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    withdrawal_id = await _withdrawn(world, zone, gone)
    public, private = await zone.dump(), await _private_dump(world)

    await _handle(world, zone, gone, withdrawal_id)

    assert await zone.dump() == public
    assert await _private_dump(world) == private


async def test_a_rebuild_writes_the_same_notice(world: World, zone: Zone):
    """ADR 0073: the notice is derived from the private zone (the history and the request)."""
    publication_id, (_kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    await _withdrawn(world, zone, gone)
    rows, bucket = await _public_rows(zone), dict(zone.bucket.objects)

    await _wipe(zone)
    report = await _rebuild(world, zone)

    assert report.complete
    assert report.rebuilt == [publication_id]
    assert _without_dates(await _public_rows(zone)) == _without_dates(rows)
    assert zone.bucket.objects == bucket


async def test_a_suspended_publication_shows_the_notice_once_resumed(world: World, zone: Zone):
    publication_id, (_kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    await _suspend(world, zone, publication_id)
    zone.purger.purged.clear()

    await _withdrawn(world, zone, gone)

    assert zone.purger.purged == []  # no public copy to touch
    await _service(world).resume(_admin(world), publication_id)
    assert await _republish(world, zone, publication_id)
    assert await _numbers(zone) == [1, 2]
    ((notice,),) = await zone.sql("SELECT withdrawn_notice FROM pub.page WHERE number = 2")
    assert notice == NOTICE
    assert GONE_TEXT not in await zone.dump()


async def test_the_last_page_withdraws_the_publication(world: World, zone: Zone):
    _publication_id, (only,) = await _online(world, zone, GONE_TEXT)

    await _withdrawn(world, zone, only)

    ((state,),) = await world.sql("SELECT state::text FROM app.publication")
    assert state == "withdrawn"
    ((details,),) = await world.sql(
        "SELECT details::text FROM app.publication_history WHERE event = 'WITHDRAWN'"
    )
    assert '"page_withdrawn"' in details


async def test_an_erratum_of_the_withdrawn_page_no_longer_links_to_it(world: World, zone: Zone):
    """The notice corrects nothing and is no erratum (ADR 0072 decision 8, as for a removal)."""
    first, _ = await _page(world, _text(KEPT_TEXT), recognized={0: KEPT_TEXT})
    erratum, _ = await _future(world, _text(GONE_TEXT), corrects=first)
    request_id, run_id = await _ready(world)
    assert await _publish(world, zone, request_id, run_id) is not None
    assert await _links(zone) == {1: (2, None), 2: (None, 1)}

    await _withdrawn(world, zone, erratum)

    assert await _links(zone) == {1: (None, None), 2: (None, None)}


# --- Decision C: a source that is a withdrawn page no longer counts -----------------------------


async def test_a_block_whose_only_source_is_withdrawn_shows_unsourced(world: World, zone: Zone):
    cited, _ = await _page(world, _text(GONE_TEXT), recognized={0: GONE_TEXT})
    await _cited(world, cited, KEPT_TEXT)
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    assert await _unsourced(zone) == {1: [True], 2: [False]}
    zone.purger.purged.clear()
    private = await world.sql("SELECT row_to_json(s)::text FROM app.block_source s")

    await _withdrawn(world, zone, cited)

    assert await _unsourced(zone) == {2: [True]}  # INV-8: « Non sourcé » online
    assert zone.purger.purged == [outcome.publication_id] * 2  # the notice, then the block
    assert await world.sql("SELECT row_to_json(s)::text FROM app.block_source s") == private
    # The rebuild counts the live sources only: the same rows.
    rows = await _public_rows(zone)
    await _wipe(zone)
    assert (await _rebuild(world, zone)).complete
    assert _without_dates(await _public_rows(zone)) == _without_dates(rows)


# --- Where it runs -------------------------------------------------------------------------


async def test_the_handler_refuses_to_run_outside_worker_publisher():
    received = _received(new_id(), new_id(), None, new_id())
    with pytest.raises(RuntimeError, match="worker-publisher"):
        await handlers.on_page_withdrawn(None, received)  # type: ignore[arg-type]
