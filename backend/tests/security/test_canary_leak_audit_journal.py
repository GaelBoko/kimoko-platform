# ruff: noqa: F811  (fixtures imported by name)
"""What the journal of an organisation gives away (`GET /audit`, E13.1a; INV-5, INV-6, INV-9).

Ben creates a document whose title, and a page whose title, author and text, are canaries; an
operation of organisation C carries a canary code. Dan, administrator of B, reads the entries of
these operations by their identifiers, without any canary nor the e-mail address of a member.
"""

from __future__ import annotations

from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.main_api import PREFIX
from tests.integration.documents.conftest import client, people  # noqa: F401
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_documents_api import _create
from tests.integration.documents.test_pages_api import _add
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

URL = f"{PREFIX}/audit"
CANARY = "canarijournal"


async def test_the_journal_holds_no_content_and_nothing_of_another_organisation(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
):
    document = (await _create(client, title=f"{CANARY} titre")).json()["id"]
    page = await _add(
        client,
        document,
        title=f"{CANARY} page",
        author_label=f"{CANARY} personne",
        blocks=[_text(f"{CANARY} texte")],
    )
    assert page.status_code == 201, page.text
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_C)) as uow:
        await AuditLog().append(
            uow,
            AuditActor.user(people["sub-fay"], ["author"]),
            AuditOperation.DOCUMENT_CREATED,
            "document",
            people["sub-fay"],
            {"code": f"{CANARY}-org-c"},
        )

    read = await client.get(URL, headers=_headers("sub-dan+mfa", ORG_B))
    assert read.status_code == 200, read.text
    objects = {(i["operation"], i["object_id"]) for i in read.json()["items"]}
    assert {("DOCUMENT_CREATED", document), ("PAGE_CREATED", page.json()["id"])} <= objects
    assert CANARY not in read.text
    assert "@example.org" not in read.text

    # Naming the object or the member of the other organisation gives an empty list, no hint.
    for name in ("object_id", "actor_id"):
        aimed = await client.get(
            URL,
            params={name: str(people["sub-fay"])},
            headers=_headers("sub-dan+mfa", ORG_B),
        )
        assert (aimed.status_code, aimed.json()) == (200, {"items": [], "next_cursor": None})
