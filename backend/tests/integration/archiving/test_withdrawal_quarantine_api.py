"""Reading a withdrawn page (E12.4b3; H-02; SECURITY_MODEL.md §5.3 `page.quarantine.read`, §9;
API_SPECIFICATION.md §7.2; INV-4, INV-5, INV-6, INV-8).

People (`people`): in B, Ben author, Cleo archivist, Dan administrator, Gus a second archivist
granted later; in C, Fay. Approvers carry the second factor (`+mfa`).

Canary: the text of a withdrawn page reaches its two approvers only; anyone else who reads the
page gets its notice and no block, and the journal holds identifiers only.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from tests.fixtures.archive_api import (  # noqa: F401
    TITLE_CANARY,
    ArchiveEnv,
    archive_env,
    client,
    people,
)
from tests.integration.archiving.test_withdrawal_api import (
    ADMIN,
    ARCHIVIST,
    NOTICE,
    REASON,
    TEXT_CANARY,
    _act,
    _ask,
    _get,
    _sealed,
)
from tests.integration.documents.test_blocks_api import _call
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _grant, _user_id

pytestmark = pytest.mark.docker


async def _withdraw(env: ArchiveEnv, page_id: str) -> str:
    withdrawal = (await _ask(env, page_id)).json()["id"]
    for subject in (ADMIN, ARCHIVIST):
        done = await _act(env, withdrawal, "approve", subject)
        assert done.status_code == 200, done.text
    return str(withdrawal)


async def _quarantine_reads(env: ArchiveEnv, page_id: str) -> list[tuple[UUID, str]]:
    rows = await env.rows(
        "SELECT actor_id, details::text AS d FROM app.audit_log"
        " WHERE operation = 'PAGE_QUARANTINE_READ' AND object_type = 'page' AND object_id = $1"
        " ORDER BY seq",
        UUID(page_id),
    )
    return [(r["actor_id"], r["d"]) for r in rows]


def _shown(response: httpx.Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_the_two_approvers_read_the_withdrawn_page_and_each_read_is_journalled(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    page = await _sealed(env)
    withdrawal = await _withdraw(env, page)

    for subject in (ADMIN, ARCHIVIST):
        response = await _get(env, f"/pages/{page}", subject)
        body = _shown(response)
        assert body["state"] == "withdrawn"
        assert body["withdrawal"]["quarantine_read"] is True
        assert body["withdrawal"]["public_notice"] == NOTICE
        assert body["blocks"] != []
        assert TEXT_CANARY in response.text  # the approvers read the content (quarantine)

    reads = await _quarantine_reads(env, page)
    assert [who for who, _ in reads] == [people["sub-dan"], people["sub-cleo"]]
    for _, details in reads:
        entry = json.loads(details)
        assert entry == {"withdrawal_id": withdrawal, "document_id": entry["document_id"]}
        for text in (TEXT_CANARY, TITLE_CANARY, REASON, NOTICE):
            assert text not in details  # identifiers only (INV-6)


async def test_no_one_else_reads_the_content_of_a_withdrawn_page(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    page = await _sealed(env)
    await _withdraw(env, page)
    # A second archivist, who did not approve this withdrawal.
    gus = await _user_id(env.sessions, "sub-gus")
    await _grant(env.pg, ORG_B, gus, "archivist")

    for subject in ("sub-ben", "sub-gus+mfa"):
        response = await _get(env, f"/pages/{page}", subject)
        body = _shown(response)
        assert body["state"] == "withdrawn"
        assert body["withdrawal"]["quarantine_read"] is False
        assert body["withdrawal"]["public_notice"] == NOTICE  # the notice, not the content
        assert body["blocks"] == []
        assert TEXT_CANARY not in response.text, subject  # canary (H-02, INV-9)
    assert (await _get(env, f"/pages/{page}", "sub-fay", ORG_C)).status_code == 404  # INV-5
    absent = await _get(env, f"/pages/{page}/files/{new_id()}:download-url", "sub-ben")
    assert absent.status_code == 404
    assert await _quarantine_reads(env, page) == []  # only an approver's read is journalled


async def test_an_archived_page_has_no_withdrawal(archive_env: ArchiveEnv, people: dict[str, UUID]):
    env = archive_env
    page = await _sealed(env)
    body = _shown(await _get(env, f"/pages/{page}", "sub-ben"))
    assert body["withdrawal"] is None
    assert TEXT_CANARY in json.dumps(body)


async def test_decision_c_a_block_citing_only_a_withdrawn_page_shows_unsourced(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    cited = await _sealed(env)
    source = await _call(
        env.client,
        "POST",
        "/sources",
        body={"source_type": "book", "reference_text": "Page citée", "archived_page_id": cited},
    )
    assert source.status_code == 201, source.text
    _, page = await env.complete_page()
    shown = _shown(await _get(env, f"/pages/{page}", "sub-ben"))
    block = shown["blocks"][0]["id"]
    etag = (await _get(env, f"/pages/{page}", "sub-ben")).headers["ETag"]
    link = await _call(
        env.client,
        "POST",
        f"/blocks/{block}/sources",
        etag,
        body={"source_id": source.json()["id"]},
    )
    assert link.status_code == 201, link.text
    token = (await env.preview(page))["archive_token"]
    assert (await env.archive(page, token)).status_code == 200
    assert _shown(await _get(env, f"/pages/{page}", "sub-ben"))["blocks"][0]["unsourced"] is False

    await _withdraw(env, cited)
    after = _shown(await _get(env, f"/pages/{page}", "sub-ben"))["blocks"][0]
    assert after["unsourced"] is True  # decision C: « Non sourcé » at reading (INV-8)
    (links,) = await env.rows(
        "SELECT count(*) AS n FROM app.block_source WHERE block_id = $1", UUID(block)
    )
    assert links["n"] == 1  # nothing private written: the link stays
