"""Status and validation of a block (E4.5b; R19, H-01, DOM-08, H-35, DB-12, INV-5, INV-7, SEC-01).

Canary: the reason of a change in Ben's draft is given to nobody who may not read the block.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import httpx
import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.ids import new_id
from kimoko.core.security.access import AccessPolicy
from kimoko.core.tenancy import ContextKind
from kimoko.modules.documents.services.trust import TrustService
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _call, _draft, _journal, _rich, _text
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _mark_archived, _page
from tests.integration.identity.test_me_api import ORG_B, ORG_C

pytestmark = pytest.mark.docker

CANARY = "canari-e45-raison"
ARCHIVIST = "sub-cleo+mfa"


async def _trust(
    client: httpx.AsyncClient,
    block_id: str,
    *,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    reason: str = CANARY,
    **body: object,
) -> httpx.Response:
    return await _call(
        client,
        "POST",
        f"/blocks/{block_id}/trust",
        subject=subject,
        org=org,
        body={"reason": reason} | body,
    )


async def test_the_author_qualifies_a_draft_block_and_asks_for_review(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    _, page, etag = await _draft(client, _text("Récit"))
    block_id = page["blocks"][0]["id"]

    changed = await _trust(
        client, block_id, status="interpretation", validation_level="under_review"
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["trust"] == {
        "status": "interpretation",
        "origin": "human",
        "validation_level": "under_review",
        "validated_by": None,
        "validated_at": None,
    }
    assert len(changed.json()["status_change_ids"]) == 2
    assert (await _page(client, page["id"])).headers["ETag"] != etag
    history = await _call(client, "GET", f"/blocks/{block_id}/trust-history")
    assert {(i["field"], i["old_value"], i["new_value"]) for i in history.json()["items"]} == {
        ("status", "documented_fact", "interpretation"),
        ("validation_level", "proposed", "under_review"),
    }
    journal = await _journal(kimoko_postgres_at_head, "STATUS_CHANGED")
    assert len(journal) == 2
    assert CANARY not in str(journal)

    # The author does not validate (DOM-08), and no longer changes an examined status (H-35).
    refused = await _trust(client, block_id, validation_level="validated")
    assert refused.status_code == 403
    assert refused.json()["code"] == "VALIDATION_TRANSITION_FORBIDDEN"
    relabel = await _trust(client, block_id, status="documented_fact")
    assert relabel.status_code == 403


async def test_the_archivist_validates_an_archived_block(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    document_id, page, _ = await _draft(client, _text("Récit"))
    await _mark_archived(kimoko_postgres_at_head, document_id, page["id"], people["sub-ben"])
    block_id = page["blocks"][0]["id"]
    before = (await _page(client, page["id"])).headers["ETag"]

    without = await _trust(client, block_id, subject="sub-cleo", validation_level="under_review")
    assert without.json()["code"] == "MFA_REQUIRED"
    skipped = await _trust(client, block_id, subject=ARCHIVIST, validation_level="validated")
    assert skipped.json()["code"] == "VALIDATION_TRANSITION_FORBIDDEN"

    done: dict[str, Any] = {}
    for level in ("under_review", "validated"):
        response = await _trust(client, block_id, subject=ARCHIVIST, validation_level=level)
        assert response.status_code == 200, response.text
        done = response.json()
    assert done["trust"]["validated_by"] == str(people["sub-cleo"])
    contested = await _trust(client, block_id, subject=ARCHIVIST, validation_level="contested")
    assert contested.json()["trust"]["validated_by"] is None
    # INV-1: the trust evolves, the archived page is not updated.
    assert (await _page(client, page["id"])).headers["ETag"] == before


async def test_the_reason_and_the_status_are_checked(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    _, page, _ = await _draft(client, _text("Récit"))
    block_id = page["blocks"][0]["id"]
    for body in (
        {},
        {"status": "documented_fact"},  # unchanged
        {"status": "interpretation", "reason": "  x "},
        {"origin": "ai"},
    ):
        refused = await _trust(client, block_id, **body)
        assert refused.status_code == 422, body


async def test_others_neither_change_nor_read_the_history(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    _, page, _ = await _draft(client, _text("Récit"))
    block_id = page["blocks"][0]["id"]
    assert (await _trust(client, block_id, status="hypothesis")).status_code == 200

    for subject, org in (
        ("sub-ada", ORG_B),
        (ARCHIVIST, ORG_B),
        ("sub-dan+mfa", ORG_B),
        ("sub-fay", ORG_C),
    ):
        changed = await _trust(client, block_id, subject=subject, org=org, status="interpretation")
        assert changed.status_code == 404, subject
        history = await _call(
            client, "GET", f"/blocks/{block_id}/trust-history", subject=subject, org=org
        )
        assert history.status_code == 404, subject
        assert CANARY not in history.text


async def test_editing_the_content_resets_the_validation(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    """H-35: what was examined is not what is now written."""
    _, page, _ = await _draft(client, _text("Récit"))
    block_id = page["blocks"][0]["id"]
    assert (await _trust(client, block_id, validation_level="under_review")).status_code == 200
    etag = (await _page(client, page["id"])).headers["ETag"]

    captioned = await _call(
        client, "PATCH", f"/blocks/{block_id}", etag, body={"caption": "Légende"}
    )
    assert captioned.json()["trust"]["validation_level"] == "under_review"
    edited = await _call(
        client,
        "PATCH",
        f"/blocks/{block_id}",
        captioned.headers["ETag"],
        body={"text_content": _rich("Autre récit")},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["trust"]["validation_level"] == "proposed"
    history = await _call(client, "GET", f"/blocks/{block_id}/trust-history")
    assert history.json()["items"][0]["reason"] == "content_changed"


async def test_ai_content_is_not_a_documented_fact_without_an_archived_source(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    """INV-7. No AI writes before phase 2: the origin is set here as the owner."""
    pg = kimoko_postgres_at_head
    target_document, target, _ = await _draft(client, _text("Page citée"))
    await _mark_archived(pg, target_document, target["id"], people["sub-ben"])
    _, page, _ = await _draft(client, _text("Proposé par l'IA"))
    block_id = page["blocks"][0]["id"]
    await _owner_sql(
        pg,
        ORG_B,
        "UPDATE app.block SET origin = 'ai', status = 'hypothesis' WHERE id = $1",
        UUID(block_id),
    )

    refused = await _trust(client, block_id, status="documented_fact")
    assert refused.json()["code"] == "DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE"

    etag = (await _page(client, page["id"])).headers["ETag"]
    source = {"source_type": "book", "reference_text": "R", "archived_page_id": target["id"]}
    cited = await _call(
        client, "POST", f"/blocks/{block_id}/sources", etag, body={"source": source}
    )
    assert cited.status_code == 201, cited.text
    accepted = await _trust(client, block_id, status="documented_fact")
    assert accepted.status_code == 200, accepted.text

    # ADR 0030: the last archived citation of that fact cannot be removed (deferred trigger,
    # translated at commit). The person first changes the status of the block.
    etag = (await _page(client, page["id"])).headers["ETag"]
    removal = await _call(
        client, "DELETE", f"/blocks/{block_id}/sources/{cited.json()['id']}", etag
    )
    assert removal.status_code == 422, removal.text
    assert removal.json()["code"] == "DOCUMENTED_FACT_REQUIRES_ARCHIVED_SOURCE"


async def test_a_system_actor_never_validates():
    """INV-7: the AI acts as a system actor; refused before anything is read."""
    policy = cast(AccessPolicy, SimpleNamespace(context=SimpleNamespace(kind=ContextKind.SYSTEM)))
    service = TrustService(cast(Any, None))  # Any: the database is never reached
    with pytest.raises(KimokoError) as refused:
        await service.change(
            policy, new_id(), status=None, validation_level="validated", reason="auto"
        )
    assert refused.value.code is ErrorCode.AI_CANNOT_VALIDATE


async def test_removing_a_source_resets_the_validation_but_adding_one_does_not(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    """H-35: the examination covered the source that is now gone."""
    _, page, etag = await _draft(client, _text("Récit"))
    block_id = page["blocks"][0]["id"]
    path = f"/blocks/{block_id}/sources"
    first = {"source": {"source_type": "book", "reference_text": "Registre"}}
    cited = await _call(client, "POST", path, etag, body=first)
    assert cited.status_code == 201, cited.text
    source_id = cited.json()["id"]
    assert (await _trust(client, block_id, validation_level="under_review")).status_code == 200

    etag = (await _page(client, page["id"])).headers["ETag"]
    second = {"source": {"source_type": "book", "reference_text": "Lettre"}}
    added = await _call(client, "POST", path, etag, body=second)
    assert added.status_code == 201, added.text
    kept = (await _page(client, page["id"])).json()["blocks"][0]
    assert kept["trust"]["validation_level"] == "under_review"

    removed = await _call(client, "DELETE", f"{path}/{source_id}", added.headers["ETag"])
    assert removed.status_code == 204, removed.text
    reset = await _page(client, page["id"])
    assert reset.json()["blocks"][0]["trust"]["validation_level"] == "proposed"
    assert removed.headers["ETag"] == reset.headers["ETag"]
    history = await _call(client, "GET", f"/blocks/{block_id}/trust-history")
    assert history.json()["items"][0]["reason"] == "source_removed"
