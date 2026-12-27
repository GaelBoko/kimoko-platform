# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`PublicationLifecycleService.expire_due` and the daily task `publication.expire_due`
(E12.1a, ADR 0083; R17, H-23; INV-5, INV-6).

Real private database (`app_rw` through the service). The publications are written by SQL as the
publisher leaves them (`test_future_pages.published`); their `expires_at` is set by SQL around the
database clock.
"""

from __future__ import annotations

import json
from uuid import UUID

import pytest

from kimoko.core.ids import new_id
from kimoko.modules.publication.services.lifecycle import PublicationLifecycleService
from tests.fixtures.identity import owner_connection
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_documents_api import _create
from tests.integration.identity.test_me_api import ORG_B, ORG_C
from tests.integration.publication.test_future_pages import Published, owner_sql, published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker

PAST = "now() - interval '1 hour'"
FUTURE = "now() + interval '1 day'"


async def _online(world: World, expires: str | None) -> Published:
    await world.page(_text("une page publiée"))
    pub = await published(world)
    if expires is not None:
        await owner_sql(
            world,
            f"UPDATE app.publication SET expires_at = {expires} WHERE id = $1",  # noqa: S608
            pub.publication_id,
        )
    return pub


async def _set_state(world: World, pub: Published, state: str) -> None:
    ended = "now()" if state in ("withdrawn", "expired") else "NULL"
    await owner_sql(
        world,
        f"UPDATE app.publication SET state = $2::app.publication_state, ended_at = {ended}"  # noqa: S608
        " WHERE id = $1",
        pub.publication_id,
        state,
    )
    await owner_sql(
        world,
        "UPDATE app.publication_request SET state = $2::app.publication_request_state"
        " WHERE id = $1",
        pub.request_id,
        state,
    )


async def _states(world: World, pub: Published) -> tuple[str, str]:
    (row,) = await world.sql(
        "SELECT p.state::text AS p, r.state::text AS r FROM app.publication p"
        " JOIN app.publication_request r ON r.id = p.request_id WHERE p.id = $1",
        pub.publication_id,
    )
    return row["p"], row["r"]


async def _publication_of_c(world: World) -> UUID:
    """A `published` publication of organisation C, expired, written by SQL in C's context."""
    created = await _create(world.client, "sub-fay", ORG_C, title="Fonds de C")
    assert created.status_code == 201, created.text
    document = UUID(created.json()["id"])
    request_id, publication_id = new_id(), new_id()
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_C))
            await conn.execute(
                "INSERT INTO app.publication_request (id, organization_id, document_id, state,"
                " requested_by, requested_at, updated_at, public_title, license, download_terms,"
                " include_future_pages) VALUES ($1, $2, $3, 'published', $4, now(), now(),"
                " 'Fonds de C', 'CC-BY-4.0', 'view_only', true)",
                request_id, ORG_C, document, world.people["sub-fay"],
            )  # fmt: skip
            await conn.execute(
                "INSERT INTO app.publication (id, organization_id, request_id, document_id,"
                " public_slug, state, published_at, download_terms, expires_at)"
                " VALUES ($1, $2, $3, $4, 'fonds-c', 'published', now(), 'view_only',"
                " now() - interval '1 hour')",
                publication_id, ORG_C, request_id, document,
            )  # fmt: skip
    finally:
        await conn.close()
    return publication_id


async def test_a_publication_past_its_date_expires_with_its_traces(world: World):
    pub = await _online(world, PAST)

    count = await PublicationLifecycleService(world.sessions).expire_due([ORG_B])

    assert count == 1
    assert await _states(world, pub) == ("expired", "expired")
    (row,) = await world.sql(
        "SELECT ended_at, expires_at FROM app.publication WHERE id = $1", pub.publication_id
    )
    assert row["ended_at"] is not None
    (history,) = await world.sql(
        "SELECT actor_id, details FROM app.publication_history WHERE event = 'EXPIRED'"
    )
    assert history["actor_id"] is None  # the system
    assert "expires_at" in json.loads(history["details"])
    (journal,) = await world.sql(
        "SELECT actor_id, actor_system, object_id, details FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_EXPIRED'"
    )
    assert journal["actor_system"] == "system:publication-expiry"
    assert journal["actor_id"] is None
    assert journal["object_id"] == pub.publication_id
    assert json.loads(journal["details"])["to_state"] == "expired"
    (event,) = await world.sql(
        "SELECT payload FROM app.outbox_event WHERE event_type = 'PublicationExpired'"
    )
    assert json.loads(event["payload"])["publication_id"] == str(pub.publication_id)
    assert (
        await world.sql("SELECT 1 FROM app.outbox_event WHERE event_type = 'PublicationWithdrawn'")
        == []
    )


@pytest.mark.parametrize("expires", [FUTURE, None])
async def test_a_publication_not_due_stays_published(world: World, expires: str | None):
    pub = await _online(world, expires)

    assert await PublicationLifecycleService(world.sessions).expire_due([ORG_B]) == 0

    assert await _states(world, pub) == ("published", "published")
    assert await world.sql("SELECT 1 FROM app.publication_history WHERE event = 'EXPIRED'") == []


@pytest.mark.parametrize("state", ["suspended", "withdrawn"])
async def test_a_suspended_or_withdrawn_publication_does_not_expire(world: World, state: str):
    pub = await _online(world, PAST)
    await _set_state(world, pub, state)

    assert await PublicationLifecycleService(world.sessions).expire_due([ORG_B]) == 0

    assert await _states(world, pub) == (state, state)
    assert (
        await world.sql(
            "SELECT 1 FROM app.outbox_event"
            " WHERE event_type IN ('PublicationWithdrawn', 'PublicationExpired')"
        )
        == []
    )


async def test_each_organisation_is_expired_in_its_own_context(world: World):
    pub = await _online(world, PAST)
    of_c = await _publication_of_c(world)
    service = PublicationLifecycleService(world.sessions)

    assert await service.expire_due([ORG_C]) == 1  # B is not seen from C (RLS)
    assert await _states(world, pub) == ("published", "published")
    assert await service.expire_due([ORG_B, ORG_C]) == 1

    assert await _states(world, pub) == ("expired", "expired")
    conn = await owner_connection(world.pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_C))
            (row,) = await conn.fetch("SELECT state::text FROM app.publication WHERE id = $1", of_c)
            in_c = await conn.fetch(
                "SELECT object_id FROM app.audit_log WHERE operation = 'PUBLICATION_EXPIRED'"
            )
    finally:
        await conn.close()
    assert row["state"] == "expired"
    assert [j["object_id"] for j in in_c] == [of_c]  # C's journal holds C's expiry only
    in_b = await world.sql(
        "SELECT object_id FROM app.audit_log WHERE operation = 'PUBLICATION_EXPIRED'"
    )
    assert [j["object_id"] for j in in_b] == [pub.publication_id]
