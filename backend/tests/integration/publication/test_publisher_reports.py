# ruff: noqa: F811  (the fixtures are imported by name)
"""The publisher files the visitors' reports for their organisation (E12.2a, ADR 0086; H-12,
ARCH-07, DB-13, SEC-16, INV-5, INV-6).

Real private and public databases; the publication is made by the real publisher with the fakes
of `test_publisher_service.py`; the reports are inserted as `public_reader` would.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import asyncpg
import pytest
from sqlalchemy import text

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.modules.publication.publisher.reports import (
    CollectedReports,
    collect_incoming_reports,
    contact_context,
)
from kimoko.modules.storage.api import LocalKeyProvider, OrganizationKeys
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B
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

MESSAGE = "MESSAGESIGNALE5521 mon grand-père est nommé page 1"
CONTACT = "CONTACTSIGNALE5521@example.org"


@pytest.fixture
async def reports_zone(zone: Zone) -> AsyncIterator[Zone]:
    yield zone
    conn = await asyncpg.connect(zone.pg.dsn("app_owner", "kimoko_public"))
    try:
        await conn.execute("TRUNCATE pub.incoming_report")
    finally:
        await conn.close()


@pytest.fixture
def keys() -> OrganizationKeys:
    return OrganizationKeys(LocalKeyProvider(secrets.token_bytes(48)))


async def _online(world: World, zone: Zone) -> UUID:
    await _page(world, _text(PUBLISHED_TEXT), recognized={0: PUBLISHED_TEXT})
    request_id, run_id = await _ready(world)
    outcome = await _publish(world, zone, request_id, run_id)
    assert outcome is not None
    return outcome.publication_id


async def _incoming(
    zone: Zone,
    publication_id: UUID,
    *,
    message: str | None = MESSAGE,
    contact: str | None = CONTACT,
    number: int | None = 1,
) -> UUID:
    report_id = new_id()
    conn = await asyncpg.connect(zone.pg.dsn("public_reader", "kimoko_public"))
    try:
        await conn.execute(
            "INSERT INTO pub.incoming_report (id, publication_id, public_page_number, reason,"
            " message, reporter_contact) VALUES ($1, $2, $3, 'personal_data', $4, $5)",
            report_id,
            publication_id,
            number,
            message,
            contact,
        )
    finally:
        await conn.close()
    return report_id


async def _collect(world: World, zone: Zone, keys: OrganizationKeys) -> CollectedReports:
    return await collect_incoming_reports(world.sessions, zone.zone, keys)


async def _filed(world: World) -> list[Any]:
    return await world.sql("SELECT * FROM app.publication_report ORDER BY created_at")


async def test_a_report_is_filed_sealed_traced_and_leaves_the_public_zone(
    world: World, reports_zone: Zone, keys: OrganizationKeys
):
    zone = reports_zone
    publication_id = await _online(world, zone)
    report_id = await _incoming(zone, publication_id)

    collected = await _collect(world, zone, keys)

    assert collected == CollectedReports(filed=1)
    assert await zone.sql("SELECT id FROM pub.incoming_report") == []  # SEC-16: gone from pub
    (row,) = await _filed(world)
    assert (row["id"], row["organization_id"], row["publication_id"]) == (
        report_id,
        ORG_B,
        publication_id,
    )
    assert (row["public_page_number"], row["reason"], row["message"]) == (
        1,
        "personal_data",
        MESSAGE,
    )
    assert row["handled_at"] is None
    sealed = bytes(row["reporter_contact_enc"])
    assert CONTACT.encode() not in sealed  # DB-13: the contact is sealed
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        opened = await keys.open(uow, ORG_B, sealed, context=contact_context(report_id))
    assert opened.decode() == CONTACT

    (history,) = await world.sql(
        "SELECT event, details::text AS details FROM app.publication_history"
        " WHERE publication_id = $1 AND event = 'REPORTED'",
        publication_id,
    )
    (journal,) = await world.sql(
        "SELECT object_id, details::text AS details FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_REPORTED'"
    )
    assert journal["object_id"] == report_id
    notices = await world.sql(
        "SELECT user_id, object_id, params::text AS params FROM app.notification"
        " WHERE kind = 'publication_reported'"
    )
    assert [n["user_id"] for n in notices] == [world.people["sub-dan"]]  # the org_admin of B
    assert notices[0]["object_id"] == report_id
    # INV-6, SECURITY_MODEL.md §11: neither the message nor the contact is copied anywhere.
    for written in (history["details"], journal["details"], notices[0]["params"]):
        assert "MESSAGESIGNALE5521" not in written
        assert "CONTACTSIGNALE5521" not in written


async def test_a_collection_replayed_files_nothing_twice(
    world: World, reports_zone: Zone, keys: OrganizationKeys
):
    zone = reports_zone
    publication_id = await _online(world, zone)
    report_id = await _incoming(zone, publication_id, contact=None)
    await _collect(world, zone, keys)
    # The publisher stopped after filing, before deleting the public row: it is still there.
    conn = await asyncpg.connect(zone.pg.dsn("public_reader", "kimoko_public"))
    try:
        await conn.execute(
            "INSERT INTO pub.incoming_report (id, publication_id, reason) VALUES ($1, $2, 'error')",
            report_id,
            publication_id,
        )
    finally:
        await conn.close()

    assert await _collect(world, zone, keys) == CollectedReports(replayed=1)
    (row,) = await _filed(world)
    assert row["reporter_contact_enc"] is None
    notices = "SELECT 1 FROM app.notification WHERE kind = 'publication_reported'"
    assert len(await world.sql(notices)) == 1
    assert await zone.sql("SELECT id FROM pub.incoming_report") == []


async def test_a_report_on_a_publication_not_in_pub_is_dropped(
    world: World, reports_zone: Zone, keys: OrganizationKeys
):
    zone = reports_zone
    await _incoming(zone, new_id())

    assert await _collect(world, zone, keys) == CollectedReports(dropped=1)
    assert await _filed(world) == []
    assert await zone.sql("SELECT id FROM pub.incoming_report") == []


async def test_reports_are_filed_in_order_and_by_batch(
    world: World, reports_zone: Zone, keys: OrganizationKeys
):
    zone = reports_zone
    publication_id = await _online(world, zone)
    first = await _incoming(zone, publication_id, message=None, contact=None, number=None)
    second = await _incoming(zone, publication_id, message=None, contact=None)

    once = await collect_incoming_reports(world.sessions, zone.zone, keys, limit=1)

    assert once == CollectedReports(filed=1)
    assert [r["id"] for r in await _filed(world)] == [first]
    assert await _collect(world, zone, keys) == CollectedReports(filed=1)
    assert [r["id"] for r in await _filed(world)] == [first, second]


async def test_a_report_is_read_by_its_organisation_only(
    world: World, reports_zone: Zone, keys: OrganizationKeys
):
    """INV-5: RLS of `publication_report`, through `app_rw`."""
    zone = reports_zone
    publication_id = await _online(world, zone)
    await _incoming(zone, publication_id)
    await _collect(world, zone, keys)
    other = new_id()
    async with UnitOfWork(world.sessions, DbScope.for_organization(other)) as uow:
        assert (
            await uow.session.execute(text("SELECT count(*) FROM app.publication_report"))
        ).scalar_one() == 0
    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        assert (
            await uow.session.execute(text("SELECT count(*) FROM app.publication_report"))
        ).scalar_one() == 1
