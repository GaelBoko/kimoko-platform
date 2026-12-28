"""Reads of a withdrawn page that need a file or the publication catalog (E12.4b3; H-02; INV-4,
INV-6, INV-8; ADR 0090).

The page is archived and withdrawn by the owner, as the services would leave it (both approvals,
`executed_at`): `trg_page_withdrawn_approved` checks the approvals. People (`people`): in B, Ben
author, Cleo archivist, Dan administrator; Dan and Cleo approve, with the second factor.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.modules.documents.repositories import catalog
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _call, _draft, _file, _text
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _mark_archived
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

ADMIN, ARCHIVIST = "sub-dan+mfa", "sub-cleo+mfa"
NOTICE = "Page retirée sur décision de justice."


async def _withdraw(pg: KimokoPostgres, page_id: str, people: dict[str, UUID]) -> UUID:
    """An executed withdrawal of the page: the request, both approvals, then `withdrawn`."""
    withdrawal = new_id()
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.page_withdrawal (id, organization_id, page_id, reason_code, reason_text,"
        " public_notice, crypto_shred, requested_by, requested_at, approved_by_admin,"
        " approved_by_admin_at, approved_by_archivist, approved_by_archivist_at, executed_at)"
        " VALUES ($1, $2, $3, 'legal_obligation', 'Une décision de justice impose le retrait.',"
        " $4, false, $5, now(), $6, now(), $7, now(), now())",
        withdrawal,
        ORG_B,
        UUID(page_id),
        NOTICE,
        people["sub-ben"],
        people["sub-dan"],
        people["sub-cleo"],
    )
    await _owner_sql(
        pg, ORG_B, "UPDATE app.page SET state = 'withdrawn' WHERE id = $1", UUID(page_id)
    )
    return withdrawal


async def _quarantine_reads(pg: KimokoPostgres) -> list[dict[str, Any]]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            rows = await conn.fetch(
                "SELECT details::text AS d FROM app.audit_log"
                " WHERE operation = 'PAGE_QUARANTINE_READ' ORDER BY seq"
            )
    finally:
        await conn.close()
    return [json.loads(r["d"]) for r in rows]


async def test_only_an_approver_gets_the_file_of_a_withdrawn_page_and_it_is_journalled(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
) -> None:
    pg = kimoko_postgres_at_head
    image = await _file(pg, people["sub-ben"])
    document_id, page, _ = await _draft(client, {"type": "image", "file_id": image})
    await _mark_archived(pg, document_id, page["id"], people["sub-ben"])
    withdrawal = await _withdraw(pg, page["id"], people)
    path = f"/pages/{page['id']}/files/{image}:download-url"

    for subject in ("sub-ben", "sub-ada"):
        refused = await _call(client, "GET", path, subject=subject)
        assert refused.status_code == 404, subject  # quarantine (H-02)
    assert await _quarantine_reads(pg) == []

    # Without the second factor, the read of the page itself already asks for it (SEC-01).
    without = await _call(client, "GET", path, subject="sub-dan")
    assert without.json()["code"] == "MFA_REQUIRED"
    for subject in (ADMIN, ARCHIVIST):
        link = await _call(client, "GET", path, subject=subject)
        assert link.status_code == 200, link.text
    reads = await _quarantine_reads(pg)
    assert (
        reads
        == [{"withdrawal_id": str(withdrawal), "document_id": document_id, "file_id": str(image)}]
        * 2
    )


async def test_decision_c_the_unsourced_check_ignores_a_withdrawn_page(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    """The scope of a publication request counts a block citing only a withdrawn page as
    « Non sourcé » (`sources.unsourced`, INV-8); nothing is written."""
    pg = kimoko_postgres_at_head
    cited_document, cited, _ = await _draft(client, _text("Cible"))
    await _mark_archived(pg, cited_document, cited["id"], people["sub-ben"])
    source = await _call(
        client,
        "POST",
        "/sources",
        body={"source_type": "book", "reference_text": "Page", "archived_page_id": cited["id"]},
    )
    assert source.status_code == 201, source.text
    document_id, page, etag = await _draft(client, _text("Récit"))
    block = page["blocks"][0]["id"]
    linked = await _call(
        client, "POST", f"/blocks/{block}/sources", etag, body={"source_id": source.json()["id"]}
    )
    assert linked.status_code == 201, linked.text

    async def unsourced() -> bool:
        async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
            blocks = await catalog.blocks_of(uow.session, ORG_B, UUID(document_id))
        (found,) = [b for b in blocks if b.id == UUID(block)]
        return found.unsourced

    assert await unsourced() is False
    await _withdraw(pg, cited["id"], people)
    assert await unsourced() is True  # decision C
