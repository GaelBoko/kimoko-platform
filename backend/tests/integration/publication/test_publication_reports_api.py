# ruff: noqa: F811  (the `world` fixture is imported by name from the service tests)
"""`GET /publication-reports` and `POST /publication-reports/{id}/resolve`, through the real private
application (E12.2b, ADR 0086; H-12, SEC-16, DB-13; INV-4, INV-5, INV-6).

Dan is the administrator of organisation B (`+mfa`); Ben the author, Cleo an archivist, Fay an
author of organisation C. The reports are written by SQL as the publisher files them (E12.2a):
the contact sealed (here bytes standing for it), the message as the visitor wrote it.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core import clock
from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_future_pages import Published, owner_sql, published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/publication-reports"
ADMIN = "sub-dan+mfa"
MESSAGE = "La page 1 montre le nom d'une personne sans son accord."
RESOLUTION = "Vérifié : le nom apparaît bien, publication suspendue."
CONTACT = b"sealed-contact"


async def _online(world: World) -> Published:
    await world.page(_text("une page publiée"))
    return await published(world)


async def _report(world: World, pub: Published, *, minutes_ago: int = 10) -> UUID:
    report_id = new_id()
    await owner_sql(
        world,
        "INSERT INTO app.publication_report (id, organization_id, publication_id,"
        " public_page_number, reason, message, reporter_contact_enc, created_at)"
        " VALUES ($1, $2, $3, 1, 'personal_data', $4, $5, $6)",
        report_id,
        ORG_B,
        pub.publication_id,
        MESSAGE,
        CONTACT,
        clock.now() - timedelta(minutes=minutes_ago),
    )
    return report_id


async def _list(
    world: World, subject: str = ADMIN, org: UUID = ORG_B, **params: Any
) -> httpx.Response:
    return await world.client.get(URL, params=params, headers=_headers(subject, org))


async def _resolve(
    world: World,
    report_id: UUID | str,
    action: str = "none",
    subject: str = ADMIN,
    org: UUID = ORG_B,
    *,
    resolution: str = RESOLUTION,
    key: str | None = None,
    send_key: bool = True,
) -> httpx.Response:
    headers = _headers(subject, org)
    if send_key:
        headers["Idempotency-Key"] = key or str(new_id())
    return await world.client.post(
        f"{URL}/{report_id}/resolve",
        json={"resolution": resolution, "action": action},
        headers=headers,
    )


async def _stored(world: World, report_id: UUID) -> Any:
    (row,) = await world.sql(
        "SELECT handled_by, handled_at, resolution, reporter_contact_enc, message"
        " FROM app.publication_report WHERE id = $1",
        report_id,
    )
    return row


async def _publication_state(world: World, publication_id: UUID) -> str:
    (row,) = await world.sql(
        "SELECT state::text AS state FROM app.publication WHERE id = $1", publication_id
    )
    return str(row["state"])


async def test_the_administrator_reads_the_open_queue_oldest_first_without_contact(world: World):
    pub = await _online(world)
    older = await _report(world, pub, minutes_ago=20)
    newer = await _report(world, pub, minutes_ago=5)

    listed = await _list(world)

    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert [item["id"] for item in items] == [str(older), str(newer)]
    first = items[0]
    assert (first["publication_id"], first["page_number"], first["reason"]) == (
        str(pub.publication_id),
        1,
        "personal_data",
    )
    assert first["message"] == MESSAGE
    assert (first["handled_at"], first["handled_by"], first["resolution"]) == (None, None, None)
    assert "contact" not in json.dumps(first)  # the sealed contact is never given
    assert (await _list(world, state="handled")).json()["items"] == []


async def test_the_queue_is_paged_by_cursor_and_the_state_is_checked(world: World):
    pub = await _online(world)
    ids = [await _report(world, pub, minutes_ago=minutes) for minutes in (30, 20, 10)]

    first = (await _list(world, limit=2)).json()
    second = (await _list(world, limit=2, cursor=first["next_cursor"])).json()

    assert [item["id"] for item in first["items"] + second["items"]] == [str(i) for i in ids]
    assert second["next_cursor"] is None
    refused = await _list(world, state="closed")
    assert refused.status_code == 422
    assert [error["field"] for error in refused.json()["errors"]] == ["state"]
    other_query = await _list(world, state="handled", cursor=first["next_cursor"])
    assert other_query.status_code == 400  # a cursor of another query


async def test_anyone_but_the_administrator_sees_nothing_and_handles_nothing(world: World):
    pub = await _online(world)
    report_id = await _report(world, pub)

    for subject, org in (("sub-ben", ORG_B), ("sub-cleo+mfa", ORG_B), ("sub-fay", ORG_C)):
        listed = await _list(world, subject, org)
        assert (listed.status_code, listed.json()["items"]) == (200, []), subject
        assert (await _resolve(world, report_id, subject=subject, org=org)).status_code == 404
    no_factor = await _list(world, "sub-dan")
    assert (no_factor.status_code, no_factor.json()["code"]) == (403, "MFA_REQUIRED")
    assert (await _resolve(world, new_id())).status_code == 404  # unknown to the administrator

    row = await _stored(world, report_id)
    assert (row["handled_at"], row["reporter_contact_enc"]) == (None, CONTACT)


async def test_handled_without_action_the_contact_is_erased_and_the_journal_holds_no_text(
    world: World,
):
    pub = await _online(world)
    report_id = await _report(world, pub)

    done = await _resolve(world, report_id, "none")

    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["id"], body["action"], body["publication_state"]) == (
        str(report_id),
        "none",
        None,
    )
    assert body["handled_by"] == str(world.people["sub-dan"])
    row = await _stored(world, report_id)
    assert row["handled_by"] == world.people["sub-dan"]
    assert row["resolution"] == RESOLUTION
    assert row["reporter_contact_enc"] is None  # SEC-16
    assert row["message"] == MESSAGE  # DB-13: kept as written
    assert await _publication_state(world, pub.publication_id) == "published"
    (journal,) = await world.sql(
        "SELECT object_type, object_id, details FROM app.audit_log"
        " WHERE operation = 'PUBLICATION_REPORT_HANDLED'"
    )
    assert (journal["object_type"], journal["object_id"]) == ("publication_report", report_id)
    details = json.loads(journal["details"])
    assert details == {
        "publication_id": str(pub.publication_id),
        "reason": "personal_data",
        "action": "none",
        "resolution_length": len(RESOLUTION),
    }
    for text in (MESSAGE, RESOLUTION):
        assert text not in journal["details"]
    assert [item["id"] for item in (await _list(world, state="handled")).json()["items"]] == [
        str(report_id)
    ]
    assert (await _list(world)).json()["items"] == []


@pytest.mark.parametrize(("action", "state"), [("suspend", "suspended"), ("withdraw", "withdrawn")])
async def test_the_action_moves_the_publication_with_the_resolution_as_its_reason(
    world: World, action: str, state: str
):
    pub = await _online(world)
    report_id = await _report(world, pub)

    done = await _resolve(world, report_id, action)

    assert done.status_code == 200, done.text
    assert done.json()["publication_state"] == state
    assert await _publication_state(world, pub.publication_id) == state
    (history,) = await world.sql(
        "SELECT actor_id, details FROM app.publication_history"
        " WHERE event = $1 AND publication_id = $2",
        state.upper(),
        pub.publication_id,
    )
    assert history["actor_id"] == world.people["sub-dan"]
    assert json.loads(history["details"]) == {"reason": RESOLUTION}
    event = "PublicationSuspended" if action == "suspend" else "PublicationWithdrawn"
    assert len(await world.sql("SELECT 1 FROM app.outbox_event WHERE event_type = $1", event)) == 1
    operations = {
        row["operation"]
        for row in await world.sql(
            "SELECT operation FROM app.audit_log WHERE operation LIKE 'PUBLICATION_%'"
        )
    }
    assert {"PUBLICATION_REPORT_HANDLED", f"PUBLICATION_{state.upper()}"} <= operations
    assert (await _stored(world, report_id))["reporter_contact_enc"] is None


async def test_a_move_that_cannot_happen_leaves_the_report_open(world: World):
    pub = await _online(world)
    report_id = await _report(world, pub)
    await owner_sql(
        world,
        "UPDATE app.publication SET state = 'withdrawn', ended_at = now() WHERE id = $1",
        pub.publication_id,
    )
    await owner_sql(
        world,
        "UPDATE app.publication_request SET state = 'withdrawn' WHERE id = $1",
        pub.request_id,
    )

    refused = await _resolve(world, report_id, "suspend")

    assert refused.status_code == 409
    assert refused.json()["code"] == "PUBLICATION_INVALID_TRANSITION"
    row = await _stored(world, report_id)
    assert (row["handled_at"], row["reporter_contact_enc"]) == (None, CONTACT)
    assert (
        await world.sql(
            "SELECT 1 FROM app.audit_log WHERE operation = 'PUBLICATION_REPORT_HANDLED'"
        )
        == []
    )
    # Handled without action, it closes.
    assert (await _resolve(world, report_id, "none")).status_code == 200


async def test_a_report_is_handled_once_and_a_replay_gives_the_same_answer(world: World):
    pub = await _online(world)
    report_id = await _report(world, pub)
    key = str(new_id())

    first = await _resolve(world, report_id, key=key)
    replay = await _resolve(world, report_id, key=key)
    again = await _resolve(world, report_id)

    assert (first.status_code, replay.status_code) == (200, 200)
    assert replay.json() == first.json()
    assert (again.status_code, again.json()["code"]) == (409, "REPORT_ALREADY_HANDLED")
    journals = await world.sql(
        "SELECT 1 FROM app.audit_log WHERE operation = 'PUBLICATION_REPORT_HANDLED'"
    )
    assert len(journals) == 1


async def test_the_key_is_required_and_the_resolution_and_action_are_checked(world: World):
    pub = await _online(world)
    report_id = await _report(world, pub)

    assert (await _resolve(world, report_id, send_key=False)).status_code == 428
    for resolution in ("court", "x" * 1001, " " * 30):
        refused = await _resolve(world, report_id, resolution=resolution)
        assert refused.status_code == 422, resolution
        assert [e["field"] for e in refused.json()["errors"]] == ["resolution"]
    unknown = await _resolve(world, report_id, "delete")
    assert unknown.status_code == 422
    assert (await _stored(world, report_id))["handled_at"] is None
