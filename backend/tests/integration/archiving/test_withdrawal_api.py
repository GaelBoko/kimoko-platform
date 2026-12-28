"""Withdrawal requests of an archived page, double validation (E12.4a, ADR 0088) and execution at
the second approval (E12.4b, ADR 0089); H-02; API_SPECIFICATION.md §8.4, §9.13; INV-1, INV-2,
INV-5, INV-6.

People (`people`): in B, Ben and Ada authors, Cleo archivist, Dan administrator, Eve plain member;
in C, Fay. Approvers carry the second factor (`+mfa`).

Canary: the title and the text of the page never appear in a request, its list or the journal;
the journal holds identifiers and codes, never the texts of the request. Once withdrawn, the text
of the page is read by no one through the page (quarantine).
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import (  # noqa: F401
    TITLE_CANARY,
    ArchiveEnv,
    archive_env,
    client,
    people,
)
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _grant, _headers, _user_id

pytestmark = pytest.mark.docker

TEXT_CANARY = "canari-e124a-texte-de-la-page"
REASON = "Une décision de justice impose le retrait de cette page."
NOTICE = "Page retirée sur décision de justice."
ADMIN, ARCHIVIST = "sub-dan+mfa", "sub-cleo+mfa"


async def _sealed(env: ArchiveEnv) -> str:
    _, page = await env.seal_one(blocks=[_text(TEXT_CANARY)])
    return page


async def _ask(
    env: ArchiveEnv, page_id: str, subject: str = "sub-ben", org: UUID = ORG_B, **body: Any
) -> httpx.Response:
    payload = {"reason_code": "legal_obligation", "reason_text": REASON, "public_notice": NOTICE}
    return await env.client.post(
        f"{PREFIX}/pages/{page_id}/withdrawal-requests",
        json=payload | body,
        headers=_headers(subject, org) | {"Idempotency-Key": str(new_id())},
    )


async def _act(
    env: ArchiveEnv, withdrawal_id: str, action: str, subject: str, org: UUID = ORG_B
) -> httpx.Response:
    return await env.client.post(
        f"{PREFIX}/withdrawal-requests/{withdrawal_id}/{action}",
        headers=_headers(subject, org) | {"Idempotency-Key": str(new_id())},
    )


async def _get(env: ArchiveEnv, path: str, subject: str, org: UUID = ORG_B) -> httpx.Response:
    return await env.client.get(f"{PREFIX}{path}", headers=_headers(subject, org))


async def _journal(env: ArchiveEnv, withdrawal_id: str) -> list[tuple[str, dict[str, Any]]]:
    rows = await env.rows(
        "SELECT operation, details::text AS d FROM app.audit_log"
        " WHERE object_type = 'page_withdrawal' AND object_id = $1 ORDER BY seq",
        UUID(withdrawal_id),
    )
    return [(r["operation"], json.loads(r["d"])) for r in rows]


async def _page_row(env: ArchiveEnv, page_id: str) -> tuple[Any, ...]:
    (row,) = await env.rows(
        "SELECT state::text, number, sealed_hash, archived_at FROM app.page WHERE id = $1",
        UUID(page_id),
    )
    return tuple(row)


async def test_the_author_asks_and_the_archived_page_stays_intact(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    page = await _sealed(env)
    before = await _page_row(env, page)

    asked = await _ask(env, page, reason_text=f"  {REASON}  ")
    assert asked.status_code == 201, asked.text
    body = asked.json()
    assert body["page_id"] == page
    assert body["state"] == "awaiting_approvals"
    assert body["approvals"] == {"org_admin": None, "archivist": None}
    assert body["reason_text"] == REASON  # trimmed
    assert body["requested_by"] == str(people["sub-ben"])
    assert body["executed_at"] is None
    assert body["can"] == {"approve": False, "cancel": True}

    # INV-1: nothing written on the page; the request is beside it.
    assert await _page_row(env, page) == before
    journal = await _journal(env, body["id"])
    assert journal == [
        (
            "PAGE_WITHDRAWAL_REQUESTED",
            {
                "page_id": page,
                "document_id": journal[0][1]["document_id"],
                "reason_code": "legal_obligation",
                "crypto_shred": False,
            },
        )
    ]
    for text in (TITLE_CANARY, TEXT_CANARY, REASON, NOTICE):
        assert text not in json.dumps(journal)
    for text in (TITLE_CANARY, TEXT_CANARY):
        assert text not in asked.text


async def test_only_the_author_of_the_page_the_archivist_and_the_administrator_may_ask(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    page = await _sealed(env)
    for subject, org in (("sub-ada", ORG_B), ("sub-eve", ORG_B), ("sub-fay", ORG_C)):
        refused = await _ask(env, page, subject, org)
        assert refused.status_code == 404, (subject, refused.text)  # never revealed (INV-5)

    by_archivist = await _ask(env, page, ARCHIVIST)
    assert by_archivist.status_code == 201, by_archivist.text
    again = await _ask(env, page, ADMIN)
    assert again.status_code == 409
    assert again.json()["code"] == "WITHDRAWAL_ALREADY_OPEN"  # one open request per page

    cancelled = await _act(env, by_archivist.json()["id"], "cancel", ARCHIVIST)
    assert cancelled.status_code == 200, cancelled.text
    assert (await _ask(env, page, ADMIN)).status_code == 201


async def test_a_draft_is_not_withdrawn_and_the_fields_are_checked(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, draft = await env.complete_page()
    refused = await _ask(env, draft)
    assert refused.status_code == 409
    assert refused.json()["code"] == "PAGE_NOT_ARCHIVED"

    page = await _sealed(env)
    shred = await _ask(env, page, reason_code="sacred_knowledge", crypto_shred=True)
    assert shred.status_code == 422
    short = await _ask(env, page, reason_text="court", public_notice="bref")
    assert short.status_code == 422
    fields = {e["field"] for e in short.json()["errors"]}
    assert fields == {"reason_text", "public_notice"}
    assert await env.rows("SELECT id FROM app.page_withdrawal") == []


async def test_two_distinct_approvers_execute_the_withdrawal_at_the_second_approval(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    page = await _sealed(env)
    before = await _page_row(env, page)
    withdrawal = (await _ask(env, page)).json()["id"]

    assert (await _act(env, withdrawal, "approve", "sub-eve")).status_code == 404
    assert (await _act(env, withdrawal, "approve", "sub-fay", ORG_C)).status_code == 404
    by_requester = await _act(env, withdrawal, "approve", "sub-ben")
    assert by_requester.status_code == 403  # an author never approves

    first = await _act(env, withdrawal, "approve", ADMIN)
    assert first.status_code == 200, first.text
    assert first.json()["state"] == "awaiting_approvals"
    assert first.json()["approvals"]["org_admin"]["id"] == str(people["sub-dan"])
    assert await _page_row(env, page) == before  # one approval writes nothing on the page
    twice = await _act(env, withdrawal, "approve", ADMIN)
    assert twice.status_code == 403
    assert twice.json()["code"] == "WITHDRAWAL_APPROVAL_INVALID"  # one person, one seat

    second = await _act(env, withdrawal, "approve", ARCHIVIST)
    assert second.status_code == 200, second.text
    done = second.json()
    assert done["state"] == "executed"  # E12.4b: the second approval executes
    assert done["executed_at"] is not None
    assert done["can"] == {"approve": False, "cancel": False}
    assert done["approvals"]["archivist"]["id"] == str(people["sub-cleo"])
    third = await _act(env, withdrawal, "approve", ADMIN)
    assert third.status_code == 409
    assert third.json()["code"] == "WITHDRAWAL_ALREADY_EXECUTED"
    late = await _act(env, withdrawal, "cancel", "sub-ben")
    assert late.json()["code"] == "WITHDRAWAL_ALREADY_EXECUTED"

    # INV-1, INV-2: only the state moved; number, hash and date stay.
    assert await _page_row(env, page) == ("withdrawn", *before[1:])
    approvals = [d for op, d in await _journal(env, withdrawal) if op == "PAGE_WITHDRAWAL_APPROVED"]
    assert [(d["seat"], d["requester_approved"]) for d in approvals] == [
        ("org_admin", False),
        ("archivist", False),
    ]
    (executed,) = await env.rows(
        "SELECT details::text AS d FROM app.audit_log"
        " WHERE operation = 'PAGE_WITHDRAWN' AND object_type = 'page' AND object_id = $1",
        UUID(page),
    )
    entry = json.loads(executed["d"])
    assert entry == {
        "withdrawal_id": withdrawal,
        "document_id": entry["document_id"],
        "reason_code": "legal_obligation",
        "crypto_shred": False,
    }
    (event,) = await env.rows(
        "SELECT payload::text AS p FROM app.outbox_event WHERE event_type = 'PageWithdrawn'"
    )
    payload = json.loads(event["p"])
    assert payload["page_id"] == page
    assert payload["withdrawal_id"] == withdrawal
    assert payload["crypto_shred"] is False
    for text in (TITLE_CANARY, TEXT_CANARY, REASON, NOTICE):
        assert text not in executed["d"]
        assert text not in event["p"]


async def test_a_withdrawn_page_keeps_its_number_and_its_content_stays_in_quarantine(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    page = await _sealed(env)
    withdrawal = (await _ask(env, page)).json()["id"]
    for subject in (ADMIN, ARCHIVIST):
        assert (await _act(env, withdrawal, "approve", subject)).status_code == 200

    # Its two approvers read it in quarantine since E12.4b3 (test_withdrawal_quarantine_api).
    shown = await _get(env, f"/pages/{page}", "sub-ben")
    assert shown.status_code == 200, shown.text
    assert shown.json()["state"] == "withdrawn"
    assert shown.json()["blocks"] == []
    assert TEXT_CANARY not in shown.text  # canary: the content is not served to its author (H-02)
    assert (await _get(env, f"/pages/{page}", "sub-fay", ORG_C)).status_code == 404
    again = await _ask(env, page)
    assert again.status_code == 409
    assert again.json()["code"] == "PAGE_NOT_ARCHIVED"  # withdrawn is final


async def test_decision_b_the_requester_approves_only_when_alone_in_the_role(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    # Cleo is the only archivist of B: their own request may take their approval.
    alone = (await _ask(env, await _sealed(env), ARCHIVIST)).json()["id"]
    assert (await _act(env, alone, "approve", ADMIN)).status_code == 200
    own = await _act(env, alone, "approve", ARCHIVIST)
    assert own.status_code == 200, own.text
    assert own.json()["state"] == "executed"
    last = (await _journal(env, alone))[-1]
    assert last[0] == "PAGE_WITHDRAWAL_APPROVED"
    assert last[1]["requester_approved"] is True

    # A second archivist exists: Cleo can no longer approve their own request.
    gus = await _user_id(env.sessions, "sub-gus")
    await _grant(env.pg, ORG_B, gus, "archivist")
    shared = (await _ask(env, await _sealed(env), ARCHIVIST)).json()["id"]
    refused = await _act(env, shared, "approve", ARCHIVIST)
    assert refused.status_code == 403
    assert refused.json()["code"] == "WITHDRAWAL_APPROVAL_INVALID"
    accepted = await _act(env, shared, "approve", "sub-gus+mfa")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["approvals"]["archivist"]["id"] == str(gus)


async def test_the_requester_and_the_approvers_read_the_request_and_no_one_else(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    withdrawal = (await _ask(env, await _sealed(env))).json()["id"]
    path = f"/withdrawal-requests/{withdrawal}"
    for subject in ("sub-ben", ARCHIVIST, ADMIN):
        shown = await _get(env, path, subject)
        assert shown.status_code == 200, (subject, shown.text)
        for text in (TITLE_CANARY, TEXT_CANARY):
            assert text not in shown.text  # never the content of the page
    assert (await _get(env, path, "sub-ada")).status_code == 404
    assert (await _get(env, path, "sub-fay", ORG_C)).status_code == 404

    for subject, expected in (
        ("sub-ben", [withdrawal]),
        (ARCHIVIST, [withdrawal]),
        ("sub-ada", []),
    ):
        listed = await _get(env, "/withdrawal-requests", subject)
        assert listed.status_code == 200
        assert [i["id"] for i in listed.json()["items"]] == expected, subject
        assert TEXT_CANARY not in listed.text
    assert (await _get(env, "/withdrawal-requests", "sub-fay", ORG_C)).json()["items"] == []
    approved = await _get(env, "/withdrawal-requests?state=approved", ADMIN)
    assert approved.json()["items"] == []  # executed at once since E12.4b
    open_ = await _get(env, "/withdrawal-requests?state=open", ADMIN)
    assert [i["id"] for i in open_.json()["items"]] == [withdrawal]


async def test_the_requester_or_the_administrator_cancels_once(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    withdrawal = (await _ask(env, await _sealed(env))).json()["id"]
    by_archivist = await _act(env, withdrawal, "cancel", ARCHIVIST)
    assert by_archivist.status_code == 403  # neither the requester nor the administrator
    assert (await _act(env, withdrawal, "cancel", "sub-ada")).status_code == 404

    cancelled = await _act(env, withdrawal, "cancel", "sub-ben")
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["state"] == "cancelled"
    assert cancelled.json()["can"] == {"approve": False, "cancel": False}
    replay = await _act(env, withdrawal, "cancel", ADMIN)
    assert replay.status_code == 200  # already cancelled: nothing changes
    late = await _act(env, withdrawal, "approve", ADMIN)
    assert late.json()["code"] == "WITHDRAWAL_APPROVAL_INVALID"
    operations = [op for op, _ in await _journal(env, withdrawal)]
    assert operations == ["PAGE_WITHDRAWAL_REQUESTED", "PAGE_WITHDRAWAL_CANCELLED"]
