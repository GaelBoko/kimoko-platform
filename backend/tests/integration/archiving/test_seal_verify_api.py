"""`POST /pages/{id}/seal:verify` and `GET /pages/{id}/seal` on the real database and a real
MinIO (E5.8, API-08; INV-1, INV-4, INV-6, ADR 0039). The job is run as the worker runs it.

Canary: the text and the title of the page reach neither the journal nor the outbox.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Any, cast
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.config import WorkerSettings
from kimoko.core.handlers import run_handler
from kimoko.core.hashing import canonical_json, sha256_hex
from kimoko.core.jobs import JobResources
from kimoko.main_api import PREFIX
from kimoko.modules.archiving import handlers
from kimoko.modules.archiving.events import SealVerificationRequested
from kimoko.modules.storage.api import Bucket, KeyProviderError, LocalKeyProvider
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_page_sealer import (  # noqa: F401 - fixtures
    CANARY,
    Env,
    _draft,
    _one,
    _seal,
    client,
    env,
    store,
)
from tests.integration.documents.conftest import people  # noqa: F401 - fixture
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _add, _document
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker


async def _rows(pg: KimokoPostgres, sql: str, *args: object) -> list[Any]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            return list(await conn.fetch(sql, *args))
    finally:
        await conn.close()


async def _sealed_page(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    people: dict[str, UUID],
) -> UUID:
    """A sealed page of Ben with a text, an image used twice and the PDF/A: three files and the
    manifest."""
    user = people["sub-ben"]
    draft = await _draft(env, sessions, pg, user, twice=True)
    await _seal(env, sessions, user, draft)
    return draft.page_id


async def _ask(env: Env, page: UUID, subject: str = "sub-ben", org: UUID = ORG_B) -> httpx.Response:
    return await env.client.post(
        f"{PREFIX}/pages/{page}/seal:verify", headers=_headers(subject, org)
    )


async def _read(
    env: Env, page: UUID, subject: str = "sub-ben", org: UUID = ORG_B
) -> httpx.Response:
    return await env.client.get(f"{PREFIX}/pages/{page}/seal", headers=_headers(subject, org))


async def _work(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    monkeypatch: pytest.MonkeyPatch,
    *,
    provider: LocalKeyProvider | None = None,
) -> int:
    """Run every verification asked for and not yet handled; how many ran."""
    monkeypatch.setattr(handlers, "object_store", lambda _: env.store)
    monkeypatch.setattr(handlers, "key_provider", lambda _: provider or env.provider)
    events = await _rows(
        pg,
        "SELECT id FROM app.outbox_event WHERE event_type = 'SealVerificationRequested'"
        " ORDER BY occurred_at",
    )
    ran = 0
    for event in events:
        ran += await run_handler(
            sessions,
            handler="archiving.on_seal_verification_requested",
            event=SealVerificationRequested,
            body=handlers.on_seal_verification_requested,
            event_id=str(event["id"]),
            event_type=SealVerificationRequested.event_type,
            organization_id=str(ORG_B),
            resources=JobResources(sessions, settings=cast(WorkerSettings, object())),
        )
    return ran


async def _checks(pg: KimokoPostgres, page: UUID) -> list[tuple[str, str]]:
    """(role, outcome) of the checks of the files of the page, oldest first."""
    rows = await _rows(
        pg,
        "SELECT f.role::text, c.outcome FROM app.fixity_check c"
        " JOIN app.file_object f ON f.id = c.file_object_id"
        " WHERE f.object_key LIKE '%' || $1 || '%' ORDER BY c.checked_at",
        str(page),
    )
    return [(r[0], r[1]) for r in rows]


async def _integrity(env: Env, page: UUID) -> str:
    return str((await _read(env, page)).json()["integrity"]["outcome"])


async def test_an_intact_page_is_verified_file_by_file_and_journalled(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    before = (await _read(env, page)).json()
    assert before["integrity"] == {"outcome": "never_checked", "checked_at": None}
    # Anyone can recompute the seal from what is served (ROADMAP E5, demonstration).
    assert sha256_hex(canonical_json(before["manifest"])) == before["sealed_hash"]

    asked = await _ask(env, page)
    assert asked.status_code == 202, asked.text
    assert asked.headers["location"] == f"{PREFIX}/pages/{page}/seal"
    assert await _checks(pg, page) == []  # nothing computed in the request
    assert await _work(env, sessions, pg, monkeypatch) == 1

    after = (await _read(env, page)).json()["integrity"]
    assert after["outcome"] == "ok"
    assert datetime.fromisoformat(after["checked_at"]) >= datetime.fromisoformat(
        asked.json()["requested_at"]
    )
    assert sorted(await _checks(pg, page)) == [
        ("archival_rendition", "ok"),
        ("block_file", "ok"),  # used by two blocks, checked once
        ("manifest", "ok"),
    ]
    journal = await _rows(
        pg,
        "SELECT actor_id, details::text FROM app.audit_log WHERE operation = 'FIXITY_CHECKED'",
    )
    assert [r["actor_id"] for r in journal] == [people["sub-ben"]] * 3
    events = await _rows(pg, "SELECT payload::text FROM app.outbox_event")
    for text in [r["details"] for r in journal] + [r["payload"] for r in events]:
        assert CANARY not in text


async def test_demands_made_before_a_verification_ran_compute_it_once(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    for _ in range(3):
        assert (await _ask(env, page)).status_code == 202
    await _work(env, sessions, pg, monkeypatch)
    assert len(await _checks(pg, page)) == 3

    await _ask(env, page)  # a new demand, after the result: computed again
    assert await _work(env, sessions, pg, monkeypatch) == 1  # the others are already handled
    assert len(await _checks(pg, page)) == 6


@pytest.mark.parametrize("role", ["manifest", "archival_rendition", "block_file"])
async def test_an_altered_object_of_the_archive_is_detected(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
    role: str,
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    (row,) = await _rows(
        pg,
        "SELECT object_key FROM app.file_object WHERE bucket = 'archive' AND role::text = $1"
        " AND object_key LIKE '%' || $2 || '%'",
        role,
        str(page),
    )
    await env.store.put_stream(
        Bucket.ARCHIVE, row["object_key"], _one(secrets.token_bytes(200)), overwrite=True
    )

    await _ask(env, page)
    await _work(env, sessions, pg, monkeypatch)

    seen = (await _read(env, page)).json()
    assert seen["integrity"]["outcome"] == "failed"
    assert (seen["manifest"] is None) == (role == "manifest")  # never serves altered content
    assert [r for r, outcome in await _checks(pg, page) if outcome != "ok"] == [role]
    failed = await _rows(pg, "SELECT 1 FROM app.outbox_event WHERE event_type = 'FixityFailed'")
    assert len(failed) == 1


async def test_a_text_changed_in_the_database_no_longer_matches_the_manifest(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    # Only possible by disabling the guard of INV-1, as someone holding the database would.
    await _owner_sql(pg, ORG_B, "ALTER TABLE app.block DISABLE TRIGGER USER")
    try:
        await _owner_sql(
            pg,
            ORG_B,
            "UPDATE app.block SET text_plain = 'Un autre texte' WHERE page_id = $1"
            " AND type = 'text'",
            page,
        )
    finally:
        await _owner_sql(pg, ORG_B, "ALTER TABLE app.block ENABLE TRIGGER USER")

    await _ask(env, page)
    await _work(env, sessions, pg, monkeypatch)

    assert await _integrity(env, page) == "failed"
    assert [r for r, outcome in await _checks(pg, page) if outcome == "mismatch"] == ["manifest"]


class _Unreachable(LocalKeyProvider):
    async def unwrap(self, organization_id: UUID, wrapped: bytes, kek_ref: str) -> bytes:
        raise KeyProviderError("unreachable")


async def test_a_check_that_cannot_run_is_not_a_success_and_can_be_asked_again(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    await _ask(env, page)
    await _work(env, sessions, pg, monkeypatch, provider=_Unreachable(secrets.token_bytes(48)))
    assert await _integrity(env, page) == "error"
    assert await _rows(pg, "SELECT 1 FROM app.outbox_event WHERE event_type = 'FixityFailed'") == []

    await _ask(env, page)
    await _work(env, sessions, pg, monkeypatch)
    assert await _integrity(env, page) == "ok"


async def test_only_a_reader_of_an_archived_page_sees_or_checks_its_seal(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
    people: dict[str, UUID],
):
    pg = kimoko_postgres_at_head
    page = await _sealed_page(env, sessions, pg, people)
    for call in (_ask, _read):
        assert (await call(env, page, "sub-fay", ORG_C)).status_code == 404  # INV-5
    assert (await _read(env, page, "sub-ada")).status_code == 200  # H-21: archived, same org

    await _owner_sql(
        pg,
        ORG_B,
        "UPDATE app.document SET internal_visibility = 'restricted'"
        " WHERE id = (SELECT document_id FROM app.page WHERE id = $1)",
        page,
    )
    for call in (_ask, _read):
        assert (await call(env, page, "sub-ada")).status_code == 404

    created = await _add(env.client, await _document(env.client), title="Brouillon")
    draft = UUID(created.json()["id"])
    for call in (_ask, _read):
        refused = await call(env, draft)
        assert (refused.status_code, refused.json()["code"]) == (409, "PAGE_NOT_ARCHIVED")
        assert (await call(env, draft, "sub-ada")).status_code == 404  # not her draft
