# ruff: noqa: F811  (the fixtures are imported by name)
"""A person decides on a blocked future page (E11.7c, ADR 0081; R15, H-03; INV-5, INV-6, INV-11).

Real private database (`app_rw` through the services). The publication is written by SQL as the
publisher leaves it (`test_future_pages.published`); the end-to-end case uses the publisher and
its fake public zone (`test_publisher_future_pages`).
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode, KimokoError, NotFoundError
from kimoko.core.ids import new_id
from kimoko.modules.publication.domain.future_pages import FuturePageState
from kimoko.modules.publication.services.future_pages import fill_page_recheck
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C
from tests.integration.publication.test_future_pages import (
    FAILING,
    PASSING,
    UNCERTAIN,
    check,
    check_failed,
    notifications,
    owner_sql,
    page_ready_events,
    published,
)
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_future_pages import _add, _online
from tests.integration.publication.test_publisher_service import Zone, zone  # noqa: F401

pytestmark = pytest.mark.docker

CANARY = "canari-e117c-page-bloquee"
REASON = "Métadonnées vérifiées à la main : rien de sensible."


async def _blocked(world: World, examiner: Any = UNCERTAIN, text: str = CANARY) -> tuple[Any, UUID]:
    """A published request and one future page blocked by its campaign: (published, page)."""
    await world.page(_text("première"))
    pub = await published(world)
    future, _ = await world.page(_text(text))
    (outcome,) = await check(world, examiner)
    assert not outcome.ready
    return pub, future


async def _results(world: World, page_id: UUID, outcome: str = "uncertain") -> list[Any]:
    """The blocking results of that outcome in the latest campaign of the page."""
    return await world.sql(
        "SELECT r.id, r.run_id FROM app.publication_check_result r"
        " JOIN app.publication_check_run run ON run.id = r.run_id"
        " WHERE run.page_id = $1 AND r.outcome::text = $2 AND r.severity = 'blocking'"
        " AND r.overridden_by IS NULL AND run.started_at = (SELECT max(started_at)"
        " FROM app.publication_check_run WHERE page_id = $1) ORDER BY r.id",
        page_id,
        outcome,
    )


async def _lift_all(world: World, page_id: UUID) -> Any:
    done = None
    for row in await _results(world, page_id):
        done = await world.service.override(world.policy(), row["id"], REASON)
    assert done is not None
    return done


async def _recheck_refused(world: World, request_id: UUID, page_id: UUID) -> KimokoError:
    with pytest.raises(KimokoError) as refused:
        await world.service.recheck_page(world.policy(), request_id, page_id)
    return refused.value


# --- Lift a doubt --------------------------------------------------------------------------


async def test_lifting_the_doubts_of_a_blocked_page_sends_it_to_the_publisher(world: World):
    pub, future = await _blocked(world)

    done = await _lift_all(world, future)

    assert (done.page_id, done.page_ready) == (future, True)
    assert done.request.state.value == "published"  # ADR 0079: the request does not move
    (event,) = await page_ready_events(world)
    (run,) = await world.sql("SELECT id FROM app.publication_check_run WHERE page_id = $1", future)
    assert (event["page_id"], event["run_id"], event["publication_id"]) == (
        str(future),
        str(run["id"]),
        str(pub.publication_id),
    )
    history = await world.sql(
        "SELECT actor_id, details FROM app.publication_history WHERE event = 'CHECK_OVERRIDDEN'"
    )
    assert history
    assert all(h["actor_id"] == world.people["sub-ben"] for h in history)
    assert json.loads(history[-1]["details"])["page_ready"] is True
    journal = await world.sql(
        "SELECT details FROM app.audit_log WHERE operation = 'PUBLICATION_CHECK_OVERRIDDEN'"
    )
    details = json.loads(journal[-1]["details"])
    assert details["page_id"] == str(future)
    assert details["reason_length"] == len(REASON)
    assert REASON not in journal[-1]["details"]  # DB-17
    assert len(await notifications(world)) == 1  # only the one of the blocked campaign


async def test_a_failed_result_is_never_lifted_and_the_page_stays_blocked(world: World):
    """INV-11: `failed` is not a doubt."""
    _, future = await _blocked(world, FAILING)
    (failed, *_) = await _results(world, future, "failed")

    with pytest.raises(KimokoError) as refused:
        await world.service.override(world.policy(), failed["id"], REASON)

    assert refused.value.code is ErrorCode.CHECK_NOT_OVERRIDABLE
    assert refused.value.extensions["reason"] == "not_uncertain"
    assert await page_ready_events(world) == []


async def test_a_result_of_an_older_campaign_of_the_page_is_not_lifted(world: World):
    pub, future = await _blocked(world)
    (old, *_) = await _results(world, future)
    started = await world.service.recheck_page(world.policy(), pub.request_id, future)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await fill_page_recheck(
            uow,
            ORG_B,
            request_id=pub.request_id,
            publication_id=pub.publication_id,
            page_id=future,
            run_id=started.run_id,
            examiner=UNCERTAIN,
        )

    with pytest.raises(KimokoError) as refused:
        await world.service.override(world.policy(), old["id"], REASON)

    assert refused.value.extensions["reason"] == "not_latest_run"


async def test_no_lifting_while_the_publication_is_suspended(world: World):
    pub, future = await _blocked(world)
    await owner_sql(
        world, "UPDATE app.publication SET state = 'suspended' WHERE id = $1", pub.publication_id
    )
    (row, *_) = await _results(world, future)

    with pytest.raises(KimokoError) as refused:
        await world.service.override(world.policy(), row["id"], REASON)

    assert refused.value.code is ErrorCode.PUBLICATION_INVALID_TRANSITION


# --- Recheck a page ------------------------------------------------------------------------


@pytest.mark.parametrize(("examiner", "ready"), [(PASSING, True), (FAILING, False)])
async def test_a_recheck_opens_a_campaign_that_the_handler_fills(
    world: World, examiner: Any, ready: bool
):
    pub, future = await _blocked(world)

    started = await world.service.recheck_page(world.policy(), pub.request_id, future)

    assert started.state is FuturePageState.CHECKING
    (run,) = await world.sql(
        "SELECT page_id, finished_at FROM app.publication_check_run WHERE id = $1", started.run_id
    )
    assert (run["page_id"], run["finished_at"]) == (future, None)
    (event,) = await world.sql(
        "SELECT payload FROM app.outbox_event WHERE event_type = 'PublicationPageRecheckRequested'"
    )
    assert json.loads(event["payload"])["run_id"] == str(started.run_id)
    view = await world.service.get(world.policy(), pub.request_id)
    assert [p.state for p in view.future_pages] == [FuturePageState.CHECKING]

    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        outcome = await fill_page_recheck(
            uow,
            ORG_B,
            request_id=pub.request_id,
            publication_id=pub.publication_id,
            page_id=future,
            run_id=started.run_id,
            examiner=examiner,
        )

    assert outcome is not None
    assert outcome.ready is ready
    assert len(await page_ready_events(world)) == (1 if ready else 0)
    assert len(await check_failed(world)) == (1 if ready else 2)
    assert len(await notifications(world)) == (1 if ready else 2)
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        again = await fill_page_recheck(  # a replay fills nothing
            uow,
            ORG_B,
            request_id=pub.request_id,
            publication_id=pub.publication_id,
            page_id=future,
            run_id=started.run_id,
            examiner=examiner,
        )
    assert again is None


async def test_a_recheck_is_refused_while_its_campaign_runs(world: World):
    pub, future = await _blocked(world)
    await world.service.recheck_page(world.policy(), pub.request_id, future)

    refused = await _recheck_refused(world, pub.request_id, future)

    assert refused.code is ErrorCode.PUBLICATION_INVALID_TRANSITION
    assert refused.extensions["reason"] == "run_in_progress"


async def test_a_page_that_is_not_blocked_is_not_rechecked(world: World):
    await world.page(_text("première"))
    pub = await published(world)
    ready, _ = await world.page(_text("passe"))
    await check(world, PASSING)
    (first,) = pub.pages

    assert (await _recheck_refused(world, pub.request_id, ready)).extensions["reason"] == (
        "page_not_blocked"
    )
    # A page of the publication itself is published.
    assert (await _recheck_refused(world, pub.request_id, first)).extensions["reason"] == (
        "page_published"
    )


@pytest.mark.parametrize("change", ["author", "organisation"])
async def test_a_recheck_is_refused_when_the_future_pages_are_off(world: World, change: str):
    pub, future = await _blocked(world)
    if change == "author":
        await owner_sql(
            world,
            "UPDATE app.publication_request SET include_future_pages = false WHERE id = $1",
            pub.request_id,
        )
    else:
        await owner_sql(
            world,
            "UPDATE app.organization SET settings = $1::jsonb WHERE id = $2",
            '{"publication.auto_publish_future_pages": false}',
            ORG_B,
        )

    refused = await _recheck_refused(world, pub.request_id, future)

    assert refused.extensions["reason"] == "future_pages_off"


async def test_a_page_outside_the_document_or_another_organisation_is_not_found(world: World):
    """INV-5: `404`, never a hint that the request exists."""
    pub, future = await _blocked(world)

    with pytest.raises(NotFoundError):
        await world.service.recheck_page(world.policy(), pub.request_id, new_id())
    with pytest.raises(NotFoundError):
        await world.service.recheck_page(world.policy(org=ORG_C), pub.request_id, future)


# --- Read ----------------------------------------------------------------------------------


async def test_the_request_shows_where_each_future_page_stands(world: World):
    pub, blocked = await _blocked(world)
    ready, _ = await world.page(_text("passe"))
    await check(world, PASSING)

    view = await world.service.get(world.policy(), pub.request_id)

    states = {p.page_id: (p.state, p.number) for p in view.future_pages}
    assert states[blocked][0] is FuturePageState.BLOCKED
    assert states[ready][0] is FuturePageState.READY
    assert [p.number for p in view.future_pages] == sorted(n for _, n in states.values())
    await owner_sql(
        world,
        "INSERT INTO app.publication_page (id, organization_id, publication_id, source_page_id,"
        " public_number, included_block_ids, is_full_page, public_sha256, published_at)"
        " VALUES (gen_random_uuid(), $1, $2, $3, $4, '{}', true, repeat('f', 64), now())",
        ORG_B,
        pub.publication_id,
        ready,
        states[ready][1],
    )
    view = await world.service.get(world.policy(), pub.request_id)
    assert {p.page_id: p.state for p in view.future_pages}[ready] is FuturePageState.PUBLISHED


async def test_canary_the_text_of_a_blocked_page_is_in_no_trace(world: World):
    pub, future = await _blocked(world)
    await _lift_all(world, future)

    view = await world.service.get(world.policy(), pub.request_id)

    assert CANARY not in repr(view.future_pages)
    for table, column in (
        ("audit_log", "details"),
        ("publication_history", "details"),
        ("outbox_event", "payload"),
    ):
        rows = await world.sql(f"SELECT {column}::text AS v FROM app.{table}")  # noqa: S608
        assert all(CANARY not in (row["v"] or "") for row in rows)


# --- End to end ----------------------------------------------------------------------------


async def test_a_page_lifted_by_a_person_is_added_online_by_the_publisher(world: World, zone: Zone):
    request_id, publication_id = await _online(world, zone)
    future, _ = await world.page(_text("page levee puis publiee"))
    (outcome,) = await check(world, UNCERTAIN)
    assert not outcome.ready

    done = await _lift_all(world, future)
    assert done.page_ready
    (event,) = await page_ready_events(world)

    added = await _add(world, zone, request_id, publication_id, future, UUID(event["run_id"]))

    assert added is not None
    assert "page levee puis publiee" in await zone.dump()
