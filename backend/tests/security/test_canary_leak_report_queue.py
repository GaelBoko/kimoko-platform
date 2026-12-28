# ruff: noqa: F811  (fixtures imported by name)
"""What the queue of reports gives away (E12.2b, ADR 0086; INV-4, INV-5, INV-6, SEC-16).

A visitor's report on a publication of organisation B carries a canary message and a canary
contact. Ben (author), Cleo (archivist) and Fay (organisation C) read every list they can reach:
no canary. Dan, the administrator, handles it with a canary resolution and suspends the
publication: the journal (`audit_log`) holds neither the message, the contact nor the
resolution, and the contact is gone from the base (SEC-16).
"""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core import clock
from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import archive_env, client, people  # noqa: F401
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers
from tests.integration.publication.test_future_pages import owner_sql, published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/publication-reports"
MESSAGE_CANARY = "canarimessagesignalement"
CONTACT_CANARY = b"canaricontactvisiteur"
RESOLUTION_CANARY = "Traitement canariresolutionadmin, publication suspendue."


async def test_no_canary_of_a_report_leaks_to_other_members_or_to_the_journal(world: World):
    await world.page(_text("une page publiée"))
    pub = await published(world)
    report_id: UUID = new_id()
    await owner_sql(
        world,
        "INSERT INTO app.publication_report (id, organization_id, publication_id,"
        " public_page_number, reason, message, reporter_contact_enc, created_at)"
        " VALUES ($1, $2, $3, 1, 'other', $4, $5, $6)",
        report_id,
        ORG_B,
        pub.publication_id,
        MESSAGE_CANARY,
        CONTACT_CANARY,
        clock.now(),
    )

    for subject, org in (("sub-ben", ORG_B), ("sub-cleo+mfa", ORG_B), ("sub-fay", ORG_C)):
        for state in ("open", "handled"):
            listed = await world.client.get(
                URL, params={"state": state}, headers=_headers(subject, org)
            )
            assert listed.status_code == 200, subject
            assert MESSAGE_CANARY not in listed.text, subject
            assert str(report_id) not in listed.text, subject

    done = await world.client.post(
        f"{URL}/{report_id}/resolve",
        json={"resolution": RESOLUTION_CANARY, "action": "suspend"},
        headers={**_headers("sub-dan+mfa", ORG_B), "Idempotency-Key": str(new_id())},
    )
    assert done.status_code == 200, done.text
    assert MESSAGE_CANARY not in done.text

    journal = await world.sql("SELECT details::text AS details FROM app.audit_log")
    texts = " ".join(str(row["details"]) for row in journal)
    for canary in (MESSAGE_CANARY, CONTACT_CANARY.decode(), "canariresolutionadmin"):
        assert canary not in texts, canary
    (stored,) = await world.sql(
        "SELECT reporter_contact_enc FROM app.publication_report WHERE id = $1", report_id
    )
    assert stored["reporter_contact_enc"] is None
