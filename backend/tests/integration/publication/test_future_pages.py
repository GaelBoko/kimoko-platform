# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""The campaign of a future page of a publication « document entier » (E11.7a, ADR 0079; R15,
H-03; INV-3, INV-5, INV-11, DB-17).

Real private database (`app_rw` through the services). The publication is written by SQL, the way
the publisher leaves it (a `published` request, its campaign, the publication and its pages); the
pages are archived by SQL, so their `archived_at` follows the database clock: a page archived in a
later transaction is archived after the campaign.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

import pytest

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.modules.archiving.api import PageArchived
from kimoko.modules.publication import handlers
from kimoko.modules.publication.api import RequestOptions, ScopeItem
from kimoko.modules.publication.domain.inspection import Inspection
from kimoko.modules.publication.events import PublicationPublished
from kimoko.modules.publication.services.campaigns import PageExaminer
from kimoko.modules.publication.services.future_pages import (
    FuturePageOutcome,
    check_future_pages,
)
from tests.fixtures.identity import owner_connection
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C
from tests.integration.publication.test_publication_check_campaign import _Examiner
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    WHOLE,
    World,
    _page_item,
    world,
)

pytestmark = pytest.mark.docker

CANARY = "canari-e117a-page-future"
OPTIONS = RequestOptions(public_title="Mouyondzi, mémoire du village", license="CC-BY-4.0")
CLEAN = Inspection("application/pdf")
PASSING = _Examiner(("ok", "", CLEAN))
UNCERTAIN = _Examiner(("ok", "", Inspection("application/pdf", hidden_metadata={"properties": 1})))
FAILING = _Examiner(("mismatch", "", None))


@dataclass(frozen=True, slots=True)
class Published:
    request_id: UUID
    run_id: UUID
    publication_id: UUID
    pages: tuple[UUID, ...]  # the pages the publication holds


async def owner_sql(world: World, statement: str, *args: object) -> None:
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(statement, *args)
    finally:
        await conn.close()


async def published(
    world: World, scope: Sequence[ScopeItem] = (WHOLE,), *, include: bool = True
) -> Published:
    """A request « published » as the publisher leaves it: its campaign started now (after every
    page archived so far) and the publication holds every archived page of the document."""
    view = await world.service.create(
        world.policy(),
        world.document,
        scope=list(scope),
        options=replace(OPTIONS, include_future_pages=include),
    )
    request_id, run_id, publication_id = view.request.id, new_id(), new_id()
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(
                "UPDATE app.publication_request SET state = 'published' WHERE id = $1", request_id
            )
            await conn.execute(
                "INSERT INTO app.publication_check_run (id, organization_id, request_id,"
                " started_at, finished_at, engine_version, overall_outcome)"
                " VALUES ($1, $2, $3, clock_timestamp(), clock_timestamp(), '1.0.0', 'passed')",
                run_id, ORG_B, request_id,
            )  # fmt: skip
            await conn.execute(
                "INSERT INTO app.publication (id, organization_id, request_id, document_id,"
                " public_slug, state, published_at, download_terms)"
                " VALUES ($1, $2, $3, $4, 'mouyondzi', 'published', now(), 'view_only')",
                publication_id, ORG_B, request_id, world.document,
            )  # fmt: skip
            pages = await conn.fetch(
                "SELECT id, number FROM app.page WHERE document_id = $1 AND state = 'archived'"
                " ORDER BY number",
                world.document,
            )
            for page in pages:
                await conn.execute(
                    "INSERT INTO app.publication_page (id, organization_id, publication_id,"
                    " source_page_id, public_number, included_block_ids, is_full_page,"
                    " public_sha256, published_at)"
                    " VALUES ($1, $2, $3, $4, $5, '{}', true, repeat('f', 64), now())",
                    new_id(), ORG_B, publication_id, page["id"], page["number"],
                )  # fmt: skip
    finally:
        await conn.close()
    return Published(request_id, run_id, publication_id, tuple(p["id"] for p in pages))


async def check(
    world: World, examiner: PageExaminer | None = PASSING, org: UUID = ORG_B
) -> list[FuturePageOutcome]:
    async with UnitOfWork(world.sessions, DbScope.for_organization(org)) as uow:
        return await check_future_pages(uow, org, world.document, examiner=examiner)


async def page_runs(world: World) -> list[Any]:
    return await world.sql(
        "SELECT id, request_id, page_id, overall_outcome::text FROM app.publication_check_run"
        " WHERE page_id IS NOT NULL ORDER BY started_at, id"
    )


async def page_ready_events(world: World) -> list[dict[str, Any]]:
    rows = await world.sql(
        "SELECT aggregate_id, payload FROM app.outbox_event"
        " WHERE event_type = 'PublicationPageReady' ORDER BY id"
    )
    return [{"aggregate_id": r["aggregate_id"], **json.loads(r["payload"])} for r in rows]


async def notifications(world: World) -> list[Any]:
    return await world.sql(
        "SELECT user_id, kind, object_type, object_id, params FROM app.notification"
        " WHERE kind = 'publication_needs_correction'"
    )


async def check_failed(world: World) -> list[Any]:
    return await world.sql(
        "SELECT request_id, publication_id, actor_id, details FROM app.publication_history"
        " WHERE event = 'CHECK_FAILED'"
    )


async def state(world: World, request_id: UUID) -> str:
    rows = await world.sql(
        "SELECT state::text FROM app.publication_request WHERE id = $1", request_id
    )
    return str(rows[0][0])


async def nothing_happened(world: World) -> None:
    assert await page_runs(world) == []
    assert await page_ready_events(world) == []
    assert await notifications(world) == []
    assert await check_failed(world) == []


# --- A future page that passes -------------------------------------------------------------


async def test_a_future_page_whose_checks_pass_is_sent_to_the_publisher(world: World):
    await world.page(_text("première"))
    pub = await published(world)
    future, _ = await world.page(_text("ajoutée plus tard"))

    outcomes = await check(world)

    (run,) = await page_runs(world)
    assert outcomes == [FuturePageOutcome(pub.request_id, future, run["id"], True)]
    assert (run["request_id"], run["page_id"], run["overall_outcome"]) == (
        pub.request_id,
        future,
        "passed",
    )
    (event,) = await page_ready_events(world)
    assert event == {
        "aggregate_id": pub.request_id,
        "request_id": str(pub.request_id),
        "publication_id": str(pub.publication_id),
        "document_id": str(world.document),
        "page_id": str(future),
        "run_id": str(run["id"]),
    }
    assert await notifications(world) == []
    assert await check_failed(world) == []
    assert await state(world, pub.request_id) == "published"
    # The campaign of the request is still its latest (`read_last_run` ignores page campaigns).
    journal = await world.sql(
        "SELECT actor_system, object_id FROM app.audit_log WHERE operation = 'PUBLICATION_CHECKED'"
    )
    assert [(r["actor_system"], r["object_id"]) for r in journal] == [
        ("system:future-pages", pub.request_id)
    ]


async def test_the_campaign_of_a_future_page_covers_that_page_only(world: World):
    first, _ = await world.page(_text("première"))
    await published(world)
    future, _ = await world.page(_text("ajoutée plus tard"))

    await check(world)

    targets = await world.sql(
        "SELECT DISTINCT r.target_id FROM app.publication_check_result r"
        " JOIN app.publication_check_run run ON run.id = r.run_id"
        " WHERE run.page_id IS NOT NULL AND r.target_type = 'page'"
    )
    assert first not in {t["target_id"] for t in targets}
    assert {t["target_id"] for t in targets} <= {future}


# --- A future page that does not pass ------------------------------------------------------


@pytest.mark.parametrize(("examiner", "outcome"), [(FAILING, "failed"), (UNCERTAIN, "uncertain")])
async def test_a_future_page_that_does_not_pass_is_not_sent_and_the_author_is_told(
    world: World, examiner: PageExaminer, outcome: str
):
    await world.page(_text("première"))
    pub = await published(world)
    pages_before = await world.sql("SELECT row_to_json(t)::text FROM app.publication_page t")
    future, _ = await world.page(_text(CANARY))

    (done,) = await check(world, examiner)

    (run,) = await page_runs(world)
    assert done == FuturePageOutcome(pub.request_id, future, run["id"], False)
    assert run["overall_outcome"] == outcome  # INV-11: never a success
    assert await page_ready_events(world) == []
    (history,) = await check_failed(world)
    assert (history["request_id"], history["publication_id"], history["actor_id"]) == (
        pub.request_id,
        pub.publication_id,
        None,
    )
    assert json.loads(history["details"]) == {
        "page_id": str(future),
        "run_id": str(run["id"]),
        "outcome": outcome,
    }
    (note,) = await notifications(world)
    requested_by = (
        await world.sql(
            "SELECT requested_by FROM app.publication_request WHERE id = $1", pub.request_id
        )
    )[0][0]
    assert (note["user_id"], note["object_type"], note["object_id"]) == (
        requested_by,
        "publication_request",
        pub.request_id,
    )
    assert json.loads(note["params"]) == {"page_id": str(future), "page_number": 2}
    # The request stays online, the pages already published are untouched (H-03).
    assert await state(world, pub.request_id) == "published"
    assert (
        await world.sql("SELECT row_to_json(t)::text FROM app.publication_page t") == pages_before
    )
    # DB-17: no content in the history, the journal, the notification nor the outbox.
    for table in ("publication_history", "audit_log", "notification", "outbox_event"):
        dump = await world.sql(f"SELECT row_to_json(t)::text FROM app.{table} t")  # noqa: S608
        assert CANARY not in str(dump), table


async def test_without_the_tools_the_rules_on_files_are_skipped_and_the_page_waits(world: World):
    await world.page(_text("première"))
    await published(world)
    await world.page(_text("ajoutée plus tard"))

    (done,) = await check(world, None)

    assert done.ready is False
    assert await page_ready_events(world) == []
    assert len(await check_failed(world)) == 1


# --- Nothing to do -------------------------------------------------------------------------


async def test_the_organisation_turned_the_automatic_publication_off(world: World):
    await world.page(_text("première"))
    await published(world)
    await world.page(_text("ajoutée plus tard"))
    await owner_sql(
        world,
        "UPDATE app.organization SET settings = $1::jsonb WHERE id = $2",
        '{"publication.auto_publish_future_pages": false}',
        ORG_B,
    )

    assert await check(world) == []
    await nothing_happened(world)


async def test_the_author_turned_the_future_pages_off(world: World):
    await world.page(_text("première"))
    await published(world, include=False)
    await world.page(_text("ajoutée plus tard"))

    assert await check(world) == []
    await nothing_happened(world)


async def test_a_scope_restricted_to_some_pages_takes_no_future_page(world: World):
    first, _ = await world.page(_text("première"))
    await published(world, (WHOLE, _page_item(first)))
    await world.page(_text("ajoutée plus tard"))

    assert await check(world) == []
    await nothing_happened(world)


async def test_an_excluded_page_keeps_the_whole_document_but_is_never_a_future_page(
    world: World,
):
    first, _ = await world.page(_text("première"))
    excluded, _ = await world.page(_text("exclue"))
    await published(world, (WHOLE, _page_item(excluded, excluded=True)))
    future, _ = await world.page(_text("ajoutée plus tard"))

    outcomes = await check(world)

    assert [o.page_id for o in outcomes] == [future]
    assert first not in {r["page_id"] for r in await page_runs(world)}


async def test_a_page_archived_before_the_campaign_was_in_it(world: World):
    """Archived before the start of the campaign, not in the publication (no block kept, say):
    not a future page."""
    await world.page(_text("première"))
    pub = await published(world)
    late_row = await world.page(_text("seconde"))
    # Move the campaign after the second page: it was then in the campaign.
    await owner_sql(
        world,
        "UPDATE app.publication_check_run SET started_at = clock_timestamp() WHERE id = $1",
        pub.run_id,
    )
    assert late_row[0] not in pub.pages

    assert await check(world) == []
    await nothing_happened(world)


async def test_a_draft_is_never_a_future_page(world: World):
    await world.page(_text("première"))
    await published(world)
    await world.page(_text("brouillon"), archived=False)

    assert await check(world) == []
    await nothing_happened(world)


@pytest.mark.parametrize("ended", ["suspended", "withdrawn"])
async def test_a_publication_no_longer_online_takes_no_future_page(world: World, ended: str):
    await world.page(_text("première"))
    pub = await published(world)
    ended_at = "now()" if ended == "withdrawn" else "NULL"
    await owner_sql(
        world,
        f"UPDATE app.publication SET state = $1::text::app.publication_state,"  # noqa: S608
        f" ended_at = {ended_at} WHERE id = $2",
        ended,
        pub.publication_id,
    )
    await owner_sql(
        world,
        "UPDATE app.publication_request SET state = $1::text::app.publication_request_state"
        " WHERE id = $2",
        ended,
        pub.request_id,
    )
    await world.page(_text("ajoutée plus tard"))

    assert await check(world) == []
    await nothing_happened(world)


async def test_a_request_not_published_takes_no_future_page(world: World):
    """The publication is online but the request is not `published` (a row out of step)."""
    await world.page(_text("première"))
    pub = await published(world)
    await owner_sql(
        world,
        "UPDATE app.publication_request SET state = 'suspended' WHERE id = $1",
        pub.request_id,
    )
    await world.page(_text("ajoutée plus tard"))

    assert await check(world) == []
    await nothing_happened(world)


# --- Replay and isolation ------------------------------------------------------------------


async def test_a_second_call_runs_no_second_campaign(world: World):
    await world.page(_text("première"))
    await published(world)
    await world.page(_text("ajoutée plus tard"))
    assert len(await check(world)) == 1

    assert await check(world) == []
    assert len(await page_runs(world)) == 1
    assert len(await page_ready_events(world)) == 1


async def test_a_page_already_failed_is_not_checked_again_by_a_later_archive(world: World):
    await world.page(_text("première"))
    await published(world)
    failed, _ = await world.page(_text("bloquée"))
    await check(world, FAILING)
    second, _ = await world.page(_text("suivante"))

    outcomes = await check(world)

    assert [(o.page_id, o.ready) for o in outcomes] == [(second, True)]
    assert [r["page_id"] for r in await page_runs(world)] == [failed, second]


async def test_another_organisation_neither_sees_nor_touches_the_publication(world: World):
    """INV-5: run in the scope of C, the document of B is not there (RLS)."""
    await world.page(_text("première"))
    await published(world)
    await world.page(_text("ajoutée plus tard"))

    assert await check(world, org=ORG_C) == []
    await nothing_happened(world)


# --- Handlers ------------------------------------------------------------------------------


def _received(event: Any) -> Any:
    return type(
        "Received",
        (),
        {
            "organization_id": ORG_B,
            "resources": JobResources(sessions=None),  # type: ignore[arg-type]
            "event": event,
        },
    )()


async def test_the_handlers_of_page_archived_and_publication_published_run_the_campaigns(
    world: World,
):
    await world.page(_text("première"))
    pub = await published(world)
    one, _ = await world.page(_text("une"))

    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await handlers.on_page_archived(
            uow,
            _received(
                PageArchived(
                    page_id=one, document_id=world.document, number=2, sealed_hash="e" * 64
                )
            ),
        )
    two, _ = await world.page(_text("deux"))
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        await handlers.on_publication_published(
            uow,
            _received(
                PublicationPublished(
                    publication_id=pub.publication_id,
                    request_id=pub.request_id,
                    document_id=world.document,
                )
            ),
        )

    # No settings in the job: the rules on files are skipped, never passed (INV-11).
    assert [(r["page_id"], r["overall_outcome"]) for r in await page_runs(world)] == [
        (one, "skipped"),
        (two, "skipped"),
    ]
    assert await page_ready_events(world) == []
    assert len(await notifications(world)) == 2
