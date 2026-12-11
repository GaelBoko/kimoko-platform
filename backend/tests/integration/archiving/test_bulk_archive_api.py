"""`POST /documents/{id}/pages:archive` through the real private application and a real MinIO
(E5.6; H-07, API-13, INV-1, INV-2, INV-6, ADR 0036). The renderer and the validator are doubles.

Canary: the title of Ben's pages must not appear in any answer of the endpoint.
"""

from __future__ import annotations

import asyncio
import base64
import json
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.ids import new_id
from kimoko.core.security.action_tokens import ActionPurpose
from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import TITLE_CANARY, ArchiveEnv
from tests.integration.documents.test_blocks_api import _call, _text
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _page
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker


async def _drafts(env: ArchiveEnv, count: int) -> tuple[str, list[dict[str, str]]]:
    """A document of Ben with `count` previewed drafts, as items of a request."""
    document, first = await env.complete_page()
    pages = [first] + [(await env.complete_page(document))[1] for _ in range(count - 1)]
    items = [
        {"page_id": p, "archive_token": (await env.preview(p))["archive_token"]} for p in pages
    ]
    return document, items


async def _bulk(
    env: ArchiveEnv,
    document: str,
    items: list[dict[str, str]],
    *,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    key: str | None = None,
    confirm: bool = True,
) -> httpx.Response:
    return await env.client.post(
        f"{PREFIX}/documents/{document}/pages:archive",
        json={"items": items, "confirm": confirm},
        headers=_headers(subject, org) | {"Idempotency-Key": key or str(new_id())},
    )


async def _can_archive_pages(env: ArchiveEnv, document: str) -> bool:
    response = await env.client.get(
        f"{PREFIX}/documents/{document}", headers=_headers("sub-ben", ORG_B)
    )
    assert response.status_code == 200, response.text
    return response.json()["can"]["archive_pages"]


async def _states(env: ArchiveEnv, document: str) -> list[tuple[str, int | None]]:
    rows = await env.rows(
        "SELECT state::text, number FROM app.page WHERE document_id = $1"
        " ORDER BY number NULLS LAST, draft_position",
        UUID(document),
    )
    return [(r[0], r[1]) for r in rows]


def _outcomes(response: httpx.Response) -> list[str]:
    assert response.status_code == 200, response.text
    return [r["outcome"] for r in response.json()["results"]]


async def _events(env: ArchiveEnv) -> int:
    rows = await env.rows("SELECT 1 FROM app.outbox_event WHERE event_type = 'PageArchived'")
    return len(rows)


async def test_the_pages_are_archived_in_order_and_the_same_key_replays_the_answer(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 3)
    done = await _bulk(env, document, items, key="cle-du-lot-un")

    assert _outcomes(done) == ["archived"] * 3
    results = done.json()["results"]
    assert [r["page_id"] for r in results] == [i["page_id"] for i in items]
    assert [r["number"] for r in results] == [1, 2, 3]
    assert all(len(r["sealed_hash"]) == 64 and "error" not in r for r in results)
    assert TITLE_CANARY not in done.text
    again = await _bulk(env, document, items, key="cle-du-lot-un")
    assert again.json() == done.json()
    assert await _events(env) == 3  # one per page, none for the replay


async def test_the_first_failure_stops_the_run_and_keeps_what_was_archived(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 3)
    changed = items[1]["page_id"]
    etag = (await _page(env.client, changed)).headers["ETag"]
    added = await _call(env.client, "POST", f"/pages/{changed}/blocks", etag, body=_text("Ajout"))
    assert added.status_code == 201, added.text

    done = await _bulk(env, document, items)
    assert _outcomes(done) == ["archived", "failed", "not_attempted"]
    results = done.json()["results"]
    assert results[1]["error"]["code"] == "ARCHIVE_TOKEN_STALE"
    assert results[1]["error"]["title"]
    assert set(results[2]) == {"page_id", "outcome"}
    assert await _states(env, document) == [("archived", 1), ("draft", None), ("draft", None)]


async def test_an_interrupted_run_sent_again_goes_on_where_it_stopped(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 3)
    # The connection dropped after the first page: sealed, but no answer was stored.
    first = await env.archive(items[0]["page_id"], items[0]["archive_token"])
    assert first.status_code == 200, first.text

    done = await _bulk(env, document, items)
    assert _outcomes(done) == ["archived"] * 3
    assert done.json()["results"][0]["sealed_hash"] == first.json()["seal"]["sealed_hash"]
    assert await _events(env) == 3


async def test_a_page_sealed_from_another_preview_is_not_reported_as_archived(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 2)
    token = items[0]["archive_token"]
    assert (await env.archive(items[0]["page_id"], token)).status_code == 200
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    data = {k: claims[k] for k in ("page_id", "draft_hash", "preview_sha256", "preview_file_id")}
    other, _ = env.tokens.issue(
        ActionPurpose.ARCHIVE,
        organization_id=ORG_B,
        user_id=people["sub-ben"],
        data=data | {"preview_sha256": "0" * 64},
        ttl=timedelta(minutes=5),
    )
    for wrong in (other, "pas-un-jeton", items[1]["archive_token"]):
        done = await _bulk(env, document, [items[0] | {"archive_token": wrong}, items[1]])
        assert _outcomes(done) == ["failed", "not_attempted"]
        assert done.json()["results"][0]["error"]["code"] == "PAGE_SEALED"


async def test_a_selection_may_skip_drafts_but_not_change_their_order(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 3)
    for wrong in ([items[1], items[0]], [items[0], items[0]]):
        refused = await _bulk(env, document, wrong)
        assert (refused.status_code, refused.json()["code"]) == (422, "BULK_ORDER_INVALID")
    assert await _events(env) == 0  # refused as a whole
    assert _outcomes(await _bulk(env, document, [items[0], items[2]])) == ["archived"] * 2
    assert await _states(env, document) == [("archived", 1), ("archived", 2), ("draft", None)]


async def test_more_than_fifty_pages_no_page_or_no_confirmation_are_refused(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 1)
    many: list[dict[str, Any]] = [{"page_id": str(new_id()), "archive_token": "x"}] * 51
    for refused in (await _bulk(env, document, many), await _bulk(env, document, [])):
        assert (refused.status_code, refused.json()["code"]) == (422, "VALIDATION_ERROR")
    unconfirmed = await _bulk(env, document, items, confirm=False)
    assert (unconfirmed.status_code, unconfirmed.json()["code"]) == (
        422,
        "ARCHIVE_CONFIRMATION_REQUIRED",
    )
    without_key = await env.client.post(
        f"{PREFIX}/documents/{document}/pages:archive",
        json={"items": items, "confirm": True},
        headers=_headers("sub-ben", ORG_B),
    )
    assert without_key.status_code == 428
    assert await _events(env) == 0


async def test_nothing_is_archived_without_the_rights_or_across_documents(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 1)
    _, foreign = await _drafts(env, 1)
    ada = await _bulk(env, document, items, subject="sub-ada")
    fay = await _bulk(env, document, items, subject="sub-fay", org=ORG_C)
    mixed = await _bulk(env, document, items + foreign)
    assert ada.status_code in (403, 404)
    assert (fay.status_code, mixed.status_code) == (404, 404)
    assert TITLE_CANARY not in ada.text + fay.text + mixed.text
    assert await _events(env) == 0


async def test_an_organisation_can_turn_the_grouped_archiving_off(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 1)
    assert await _can_archive_pages(env, document) is True
    await _owner_sql(
        env.pg,
        ORG_B,
        "UPDATE app.organization SET settings = $1::jsonb WHERE id = $2",
        '{"archiving.allow_bulk_archive": false}',
        ORG_B,
    )
    assert await _can_archive_pages(env, document) is False
    refused = await _bulk(env, document, items)
    assert (refused.status_code, refused.json()["code"]) == (403, "FORBIDDEN_ACTION")
    assert await _events(env) == 0
    # The single archiving stays available.
    single = await env.archive(items[0]["page_id"], items[0]["archive_token"])
    assert single.status_code == 200, single.text


async def test_two_identical_runs_at_once_seal_each_page_once(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    document, items = await _drafts(env, 3)
    together = await asyncio.gather(_bulk(env, document, items), _bulk(env, document, items))
    for response in together:
        assert _outcomes(response) == ["archived"] * 3
    assert together[0].json() == together[1].json()
    assert await _states(env, document) == [("archived", 1), ("archived", 2), ("archived", 3)]
    assert await _events(env) == 3  # INV-2: one seal and one number per page
