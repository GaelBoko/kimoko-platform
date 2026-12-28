# ruff: noqa: F811  (the fixtures are imported by name)
"""A revoked consent takes its page out of every publication that shows it (E12.3, ADR 0087;
H-11, INV-1, INV-3, INV-5, INV-9, INV-12; ADR 0072 decision 8, ADR 0073, ADR 0084).

Real private and public databases; the publication is made by the real publisher with the fakes of
`test_publisher_service.py` (bucket, purge, copy maker, archived files). The handler body
`publication.on_consent_revoked` is called with the event as the outbox would hand it over; no
consent row is needed: the event carries the page.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.provenance.api import ConsentRevoked
from kimoko.modules.publication.publisher import handlers
from kimoko.modules.publication.publisher.ending import clear_public_copy
from kimoko.modules.publication.publisher.page_removal import (
    PageRemoved,
    remove_page_from_publications,
)
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_future_pages import (
    _add,
    _future,
    _links,
    _numbers,
    _page_run,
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
GONE_TEXT = "canari-e123-texte-de-la-page-revoquee"


async def _online(world: World, zone: Zone, *pages: str) -> tuple[UUID, UUID, list[UUID]]:
    """Archived pages of these texts published together: (request, publication, pages)."""
    page_ids = [(await _page(world, _text(text), recognized={0: text}))[0] for text in pages]
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    return request_id, outcome.publication_id, page_ids


def _received(page_id: UUID, zone: Zone | None, *, block_id: UUID | None = None) -> Any:
    event = ConsentRevoked(consent_id=new_id(), page_id=page_id, block_id=block_id)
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


async def _revoke(world: World, zone: Zone, page_id: UUID, *, block_id: UUID | None = None) -> Any:
    """The handler body in a transaction of B; the event it received."""
    received = _received(page_id, zone, block_id=block_id)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await handlers.on_consent_revoked(uow, received)
    return received.event


async def _remove(world: World, zone: Zone, page_id: UUID, org: UUID = ORG_B) -> list[PageRemoved]:
    async with UnitOfWork(world.sessions, DbScope.for_organization(org)) as uow:
        return await remove_page_from_publications(
            uow,
            zone.zone,
            handlers.CONSENT_REVOCATION_ACTOR,
            organization_id=org,
            page_id=page_id,
            cause="consent_revoked",
            details={},
        )


async def _pub_page_id(world: World, page_id: UUID) -> UUID:
    ((found,),) = await world.sql(
        "SELECT id FROM app.publication_page WHERE source_page_id = $1", page_id
    )
    return UUID(str(found))


# --- The whole path ------------------------------------------------------------------------


async def test_a_revoked_consent_takes_its_page_out_of_the_publication(world: World, zone: Zone):
    request_id, publication_id, (kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    gone_pub = await _pub_page_id(world, gone)
    kept_pub = await _pub_page_id(world, kept)
    assert await zone.bucket.list_keys(f"{ORG_B}/{publication_id}/{gone_pub}/")
    kept_keys = await zone.bucket.list_keys(f"{ORG_B}/{publication_id}/{kept_pub}/")
    ((datestamp_before,),) = await zone.sql("SELECT datestamp FROM pub.oai_record")
    seals = await _seals(world)
    zone.purger.purged.clear()

    event = await _revoke(world, zone, gone)

    # Public: the page, its blocks and its search entry are gone; no notice takes its number.
    assert await _numbers(zone) == [1]
    dump = await zone.dump()
    assert GONE_TEXT not in dump
    assert KEPT_TEXT in dump
    ((count, active),) = await zone.sql("SELECT public_page_count, is_active FROM pub.publication")
    assert (count, active) == (1, True)
    ((datestamp_after,),) = await zone.sql("SELECT datestamp FROM pub.oai_record")
    assert datestamp_after > datestamp_before
    assert await zone.bucket.list_keys(f"{ORG_B}/{publication_id}/{gone_pub}/") == []
    assert await zone.bucket.list_keys(f"{ORG_B}/{publication_id}/{kept_pub}/") == kept_keys
    assert all(GONE_TEXT.encode() not in data for data in zone.bucket.objects.values())
    assert zone.purger.purged == [publication_id]

    # Private: the page of the publication is withdrawn, its files marked; the other one stays.
    pages = {
        r["source_page_id"]: r["withdrawn_at"]
        for r in await world.sql("SELECT source_page_id, withdrawn_at FROM app.publication_page")
    }
    assert pages[gone] is not None
    assert pages[kept] is None
    files = await world.sql("SELECT publication_page_id, deleted_at FROM app.public_representation")
    assert files
    for row in files:
        assert (row["deleted_at"] is not None) == (row["publication_page_id"] == gone_pub)
    ((state,),) = await world.sql("SELECT state::text FROM app.publication")
    assert state == "published"

    # History and journal: identifiers and the cause, never a person nor the text (INV-6).
    ((details, actor),) = await world.sql(
        "SELECT details, actor_id FROM app.publication_history WHERE event = 'PAGE_REMOVED'"
    )
    assert actor is None
    assert '"consent_revoked"' in details
    assert str(event.consent_id) in details
    assert str(gone) in details
    journal = await world.sql(
        "SELECT actor_system, details::text FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_PAGE_REMOVED'"
    )
    assert len(journal) == 1
    assert journal[0]["actor_system"] == "system:consent-revocation"
    assert str(request_id) in journal[0]["details"]
    assert GONE_TEXT not in journal[0]["details"]

    # INV-1: the archived pages and their seals are untouched.
    assert await _seals(world) == seals


async def test_a_replay_changes_nothing(world: World, zone: Zone):
    _request_id, _publication_id, (_kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    await _revoke(world, zone, gone)
    public, private = await zone.dump(), await _private_dump(world)
    journal = await world.sql("SELECT count(*) FROM app.audit_log")

    assert await _remove(world, zone, gone) == []

    assert await zone.dump() == public
    assert await _private_dump(world) == private
    assert await world.sql("SELECT count(*) FROM app.audit_log") == journal


async def test_a_consent_on_one_block_takes_the_whole_page_out(world: World, zone: Zone):
    """The most prudent choice (ADR 0087): no partial copy is made again without its checks."""
    page_id, (block_id,) = await _page(world, _text(GONE_TEXT), recognized={0: GONE_TEXT})
    await _page(world, _text(KEPT_TEXT), recognized={0: KEPT_TEXT})
    request_id, run_id = await _ready(world)
    assert await _publish(world, zone, request_id, run_id) is not None

    await _revoke(world, zone, page_id, block_id=block_id)

    assert await _numbers(zone) == [2]
    assert GONE_TEXT not in await zone.dump()


async def test_the_last_page_withdraws_the_publication(world: World, zone: Zone):
    _request_id, publication_id, (only,) = await _online(world, zone, GONE_TEXT)

    await _revoke(world, zone, only)

    ((state, ended),) = await world.sql("SELECT state::text, ended_at FROM app.publication")
    assert state == "withdrawn"
    assert ended is not None
    ((request_state,),) = await world.sql("SELECT state::text FROM app.publication_request")
    assert request_state == "withdrawn"
    ((details, actor),) = await world.sql(
        "SELECT details, actor_id FROM app.publication_history WHERE event = 'WITHDRAWN'"
    )
    assert actor is None
    assert '"consent_revoked"' in details
    events = await world.sql(
        "SELECT count(*) FROM app.outbox_event WHERE event_type = 'PublicationWithdrawn'"
    )
    assert events[0][0] == 1
    # Then `publication.unpublish` deletes what is left of the copy (E12.1a).
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        cleared = await clear_public_copy(
            uow, zone.zone, organization_id=ORG_B, publication_id=publication_id
        )
    assert cleared is not None
    assert await zone.sql("SELECT 1 FROM pub.publication WHERE is_active") == []
    assert zone.bucket.objects == {}


async def test_a_suspended_publication_loses_the_page_privately_and_the_resumption_leaves_it_out(
    world: World, zone: Zone
):
    _request_id, publication_id, (kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    await _suspend(world, zone, publication_id)
    zone.purger.purged.clear()

    await _revoke(world, zone, gone)

    assert zone.purger.purged == []  # no public copy to touch
    ((withdrawn_at,),) = await world.sql(
        "SELECT withdrawn_at FROM app.publication_page WHERE source_page_id = $1", gone
    )
    assert withdrawn_at is not None
    ((state,),) = await world.sql("SELECT state::text FROM app.publication")
    assert state == "suspended"

    await _service(world).resume(_admin(world), publication_id)
    assert await _republish(world, zone, publication_id)

    assert await _numbers(zone) == [1]
    dump = await zone.dump()
    assert KEPT_TEXT in dump
    assert GONE_TEXT not in dump
    assert kept != gone


async def test_a_page_not_published_changes_nothing(world: World, zone: Zone):
    await _online(world, zone, KEPT_TEXT)
    other, _ = await _page(world, _text(GONE_TEXT))  # archived, never published
    public, private = await zone.dump(), await _private_dump(world)

    await _revoke(world, zone, other)

    assert await zone.dump() == public
    assert await _private_dump(world) == private


async def test_another_organisation_reaches_nothing(world: World, zone: Zone):
    """INV-5: RLS hides the publications of B from a transaction of C."""
    _request_id, _publication_id, (_kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    public, private = await zone.dump(), await _private_dump(world)

    assert await _remove(world, zone, gone, org=ORG_C) == []

    assert await zone.dump() == public
    assert await _private_dump(world) == private


async def test_a_removed_page_is_never_added_again(world: World, zone: Zone):
    """The future pages count it as published (`published_pages`): it never comes back."""
    request_id, publication_id, (_kept, gone) = await _online(world, zone, KEPT_TEXT, GONE_TEXT)
    await _revoke(world, zone, gone)
    public = await zone.dump()

    run_id = await _page_run(world, request_id, gone)
    assert await _add(world, zone, request_id, publication_id, gone, run_id) is None

    assert await zone.dump() == public


# --- Errata and the rebuild ----------------------------------------------------------------


async def test_erratum_links_follow_and_a_rebuild_writes_the_same_rows(world: World, zone: Zone):
    """ADR 0072 decision 8 and ADR 0073: once the erratum of page 1 is removed, page 1 has no
    erratum any more and `publisher rebuild` makes exactly the same public zone."""
    first, _ = await _page(world, _text(KEPT_TEXT), recognized={0: KEPT_TEXT})
    erratum, _ = await _future(world, _text(GONE_TEXT), corrects=first)
    await _page(world, _text("troisième page"))
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    assert await _links(zone) == {1: (2, None), 2: (None, 1), 3: (None, None)}

    await _revoke(world, zone, erratum)

    assert await _links(zone) == {1: (None, None), 3: (None, None)}
    rows, bucket = await _public_rows(zone), dict(zone.bucket.objects)
    await _wipe(zone)
    report = await _rebuild(world, zone)
    assert report.complete
    assert report.rebuilt == [outcome.publication_id]
    assert _without_dates(await _public_rows(zone)) == _without_dates(rows)
    assert zone.bucket.objects == bucket


async def test_the_corrected_page_removed_unlinks_its_erratum(world: World, zone: Zone):
    first, _ = await _page(world, _text(GONE_TEXT), recognized={0: GONE_TEXT})
    await _future(world, _text("erratum de la page 1"), corrects=first)
    request_id, run_id = await _ready(world)
    assert await _publish(world, zone, request_id, run_id) is not None

    await _revoke(world, zone, first)

    assert await _links(zone) == {2: (None, None)}


# --- Where it runs -------------------------------------------------------------------------


async def test_the_handler_refuses_to_run_outside_worker_publisher():
    with pytest.raises(RuntimeError, match="worker-publisher"):
        await handlers.on_consent_revoked(None, _received(new_id(), None))  # type: ignore[arg-type]
