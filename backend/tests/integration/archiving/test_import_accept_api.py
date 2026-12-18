"""Acceptance of an import: `POST /imports/{id}/accept` and `ImportAcceptance` on the real database
and a real MinIO (E7.3c, API-15; R12, INV-1, INV-2, INV-6, INV-10; ADR 0051). The renderer and the
validator are doubles, as in the archiving tests.

Canary: the title the author gave a page reaches neither the journal nor the outbox.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest

from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.errors import ErrorCode
from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from kimoko.modules.archiving.api import PageArchiveService, PageSealer
from kimoko.modules.archiving.services.import_acceptance import ImportAcceptance
from kimoko.modules.archiving.services.import_results import ImportConversionResults
from kimoko.modules.storage.api import (
    Bucket,
    FileDownloads,
    FileRole,
    OrganizationKeys,
    content_key,
    encrypt_stream,
    encrypted_size,
    object_context,
)
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.fixtures.identity import sessions  # noqa: F401
from tests.integration.archiving.test_import_api import _file, _get, _new, _post, _rows
from tests.integration.archiving.test_import_review_api import (
    REVIEWER,
    _operations,
    _patch,
    _review,
)
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker


async def _one(value: bytes) -> AsyncIterator[bytes]:
    yield value


async def _rendition(env: ArchiveEnv, user: UUID, content: bytes) -> UUID:
    """A clean PDF as the conversion leaves it: encrypted under the organisation key."""
    sha256 = hashlib.sha256(content).hexdigest()
    key = content_key(ORG_B, role=FileRole.IMPORT_RENDITION, sha256=sha256, extension="pdf")
    async with UnitOfWork(env.sessions, DbScope.for_organization(ORG_B)) as uow:
        org_key = await OrganizationKeys(env.provider).dek(uow, ORG_B)
    await env.store.put_stream(
        Bucket.WORKING,
        key,
        encrypt_stream(org_key, _one(content), context=object_context(Bucket.WORKING, key)),
    )
    file_id = new_id()
    await _owner_sql(
        env.pg,
        ORG_B,
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, encryption, scan_state, created_by) VALUES ($1, $2, 'working', $3,"
        " 'import_rendition', 'application/pdf', $4, $5, 'org_dek', 'clean', $6)",
        file_id, ORG_B, key, encrypted_size(len(content)), sha256, user,
    )  # fmt: skip
    return file_id


async def _import(env: ArchiveEnv, people: dict[str, UUID], pages: int = 2) -> str:
    """An import of Ben, converted into `pages` pages and waiting for its review."""
    user = people["sub-ben"]
    created = await _post(env.client, _new(await _file(env.pg, user)))
    import_id = str(created.json()["id"])
    whole = await _file(env.pg, user, role="import_rendition", purpose="import")
    made = [
        (
            await _rendition(env, user, f"%PDF-1.7 page {n} {new_id()}".encode()),
            await _file(env.pg, user, role="thumbnail", purpose="import"),
        )
        for n in range(1, pages + 1)
    ]
    async with UnitOfWork(env.sessions, DbScope.for_organization(ORG_B)) as uow:
        assert await ImportConversionResults().converted(
            uow,
            AuditActor.system_actor("system:test"),
            ORG_B,
            UUID(import_id),
            rendition_file_id=UUID(whole),
            engine="fake-1",
            page_rendition_file_ids=[r for r, _ in made],
            page_preview_file_ids=[UUID(p) for _, p in made],
        )
    return import_id


async def _reviewed(env: ArchiveEnv, import_id: str, pages: int = 2) -> None:
    for index in range(1, pages + 1):
        assert (await _review(env.client, import_id, index)).status_code == 200


async def _accept(
    env: ArchiveEnv,
    import_id: str,
    *,
    body: dict[str, Any] | None = None,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    key: str | None = "",
) -> httpx.Response:
    headers = _headers(subject, org)
    if key is not None:
        headers["Idempotency-Key"] = key or str(new_id())
    return await env.client.post(
        f"{PREFIX}/imports/{import_id}/accept",
        json={"unsourced_accepted": True} if body is None else body,
        headers=headers,
    )


def _acceptance(env: ArchiveEnv) -> ImportAcceptance:
    """What the worker builds: no token, the same renderer, validator and seal."""
    pages = PageArchiveService(
        env.sessions,
        store=env.store,
        keys=OrganizationKeys(env.provider),
        downloads=FileDownloads(env.store, OrganizationKeys(env.provider)),
        renderer=env.renderer,  # type: ignore[arg-type]
        validator=env.validator,  # type: ignore[arg-type]
        tokens=None,
        sealer=PageSealer(
            store=env.store, provider=env.provider, software_version="0.1.0", renderer="test"
        ),
        max_page_bytes=10_000_000,
        timeout_seconds=5,
    )
    return ImportAcceptance(env.sessions, pages, env.policies)


async def _run(env: ArchiveEnv, import_id: str) -> None:
    await _acceptance(env).run(ORG_B, UUID(import_id))


async def _state(env: ArchiveEnv, import_id: str) -> dict[str, Any]:
    return (await _get(env.client, f"/imports/{import_id}")).json()  # type: ignore[no-any-return]


async def _pages(env: ArchiveEnv, import_id: str) -> list[Any]:
    return await _rows(
        env.pg,
        "SELECT p.number, p.state::text, p.title, p.author_label, p.unsourced_accepted,"
        " p.date_precision::text FROM app.page p JOIN app.imported_file i"
        " ON i.document_id = p.document_id WHERE i.id = $1 ORDER BY p.number NULLS LAST,"
        " p.draft_position",
        UUID(import_id),
    )


# --- The request -------------------------------------------------------------------------------


async def test_accepting_moves_the_import_to_accepting_and_creates_no_page(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    import_id = await _import(env, people)
    await _reviewed(env, import_id)

    done = await _accept(env, import_id)

    assert done.status_code == 202, done.text
    assert done.json() == {"id": import_id, "state": "accepting", "pages_to_archive": 2}
    assert done.headers["Location"].endswith(f"/imports/{import_id}")
    assert (await _state(env, import_id))["unsourced_accepted"] is True
    assert await _pages(env, import_id) == []  # the pages come with the handler (INV-1)
    events = await _rows(
        env.pg, "SELECT payload::text FROM app.outbox_event WHERE event_type = 'ImportAccepted'"
    )
    assert len(events) == 1
    assert await _operations(env.pg, "IMPORT_ACCEPTED") == []  # journalled at the end


async def test_the_idempotency_key_is_required_and_a_replay_accepts_once(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    import_id = await _import(env, people)
    await _reviewed(env, import_id)

    missing = await _accept(env, import_id, key=None)
    assert missing.status_code == 428

    first = await _accept(env, import_id, key="accept-key-0001")
    again = await _accept(env, import_id, key="accept-key-0001")
    assert (first.status_code, again.status_code) == (202, 202)
    assert again.json() == first.json()
    events = await _rows(
        env.pg, "SELECT 1 FROM app.outbox_event WHERE event_type = 'ImportAccepted'"
    )
    assert len(events) == 1


async def test_every_page_must_be_reviewed(archive_env: ArchiveEnv, people: dict[str, UUID]):
    env = archive_env
    import_id = await _import(env, people, pages=3)
    assert (await _review(env.client, import_id, 2)).status_code == 200

    refused = await _accept(env, import_id)

    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "IMPORT_PAGES_NOT_REVIEWED"
    assert refused.json()["pages"] == [1, 3]
    assert (await _state(env, import_id))["state"] == "awaiting_review"


async def test_a_page_that_needs_a_consent_is_refused(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    import_id = await _import(env, people)
    page = (await _get(env.client, f"/imports/{import_id}/pages")).json()["items"][0]
    patched = await _patch(
        env.client, import_id, {"sensitivity": "community_knowledge"}, etag=page["etag"]
    )
    assert patched.status_code == 200, patched.text
    await _reviewed(env, import_id)

    refused = await _accept(env, import_id)

    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "CONSENT_REQUIRED"
    assert refused.json()["pages"] == [1]


async def test_only_the_creator_accepts_and_only_once_reviewable(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    import_id = await _import(env, people)
    await _reviewed(env, import_id)

    assert (await _accept(env, import_id, subject="sub-cleo+mfa")).status_code == 403  # archivist
    assert (await _accept(env, import_id, org=ORG_C)).status_code == 404
    assert (await _accept(env, import_id)).status_code == 202
    second = await _accept(env, import_id)
    assert second.status_code == 409
    assert second.json()["code"] == "IMPORT_NOT_REVIEWABLE"


# --- The pages ---------------------------------------------------------------------------------


async def test_the_pages_are_archived_in_order_with_the_defaults_of_the_review(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    import_id = await _import(env, people, pages=3)
    first = (await _get(env.client, f"/imports/{import_id}/pages")).json()["items"][0]
    assert (
        await _patch(env.client, import_id, {"title": REVIEWER}, etag=first["etag"])
    ).status_code == 200
    await _reviewed(env, import_id, 3)
    assert (await _accept(env, import_id)).status_code == 202

    await _run(env, import_id)

    state = await _state(env, import_id)
    assert (state["state"], state["archived_pages"], state["page_count"]) == ("accepted", 3, 3)
    pages = await _pages(env, import_id)
    assert [(p[0], p[1]) for p in pages] == [(1, "archived"), (2, "archived"), (3, "archived")]
    assert pages[0][2] == REVIEWER  # the title of the review
    assert pages[1][2].endswith("— page 2")  # DOM-10: the default title
    assert all(p[4] is True and p[5] == "undated" and p[3] for p in pages)  # undated, author, R5
    accepted = await _rows(
        env.pg, "SELECT accepted_by, accepted_at FROM app.imported_file WHERE id = $1",
        UUID(import_id),
    )  # fmt: skip
    assert accepted[0][0] == people["sub-ben"]
    assert accepted[0][1] is not None
    assert len(await _operations(env.pg, "PAGE_ARCHIVED")) == 3
    [(entry,)] = await _operations(env.pg, "IMPORT_ACCEPTED")
    assert '"page_count": 3' in entry
    for sql in (
        "SELECT 1 FROM app.audit_log WHERE details::text LIKE $1",
        "SELECT 1 FROM app.outbox_event WHERE payload::text LIKE $1",
    ):
        assert await _rows(env.pg, sql, f"%{REVIEWER}%") == []  # INV-6: no title in a journal
    await _run(env, import_id)  # a second run finds nothing to do
    assert len(await _operations(env.pg, "PAGE_ARCHIVED")) == 3


async def test_a_refusal_stops_the_run_and_keeps_the_pages_already_archived(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    import_id = await _import(env, people, pages=3)
    await _reviewed(env, import_id, 3)
    assert (await _accept(env, import_id)).status_code == 202
    real = env.validator.validate
    calls = 0

    async def second_fails(pdf: bytes) -> Any:
        nonlocal calls
        calls += 1
        if calls == 2:
            env.validator.outcome = "failed"
        return await real(pdf)

    env.validator.validate = second_fails  # type: ignore[method-assign]

    await _run(env, import_id)

    state = await _state(env, import_id)
    assert state["state"] == "failed"
    assert state["error_code"] == ErrorCode.ARCHIVE_PRECHECK_FAILED.value
    pages = await _pages(env, import_id)
    assert [(p[0], p[1]) for p in pages] == [(1, "archived"), (None, "draft")]  # INV-1; no 3rd page
    assert len(await _operations(env.pg, "IMPORT_ACCEPT_FAILED")) == 1
    assert await _operations(env.pg, "IMPORT_ACCEPTED") == []
    await _run(env, import_id)  # a failed import is final: nothing more is done
    assert len(await _pages(env, import_id)) == 2


async def test_a_run_that_dies_resumes_without_duplicating_a_page(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    import_id = await _import(env, people, pages=3)
    await _reviewed(env, import_id, 3)
    assert (await _accept(env, import_id)).status_code == 202
    original = env.renderer.render_counted

    async def dies_on_second(*args: Any) -> Any:
        if env.renderer.calls == 1:
            env.renderer.calls += 1
            raise ConnectionError("the store went away")
        return await original(*args)

    env.renderer.render_counted = dies_on_second  # type: ignore[method-assign]

    with pytest.raises(ConnectionError):  # not a refusal: the job is retried
        await _run(env, import_id)
    assert (await _state(env, import_id))["state"] == "accepting"
    assert [(p[0], p[1]) for p in await _pages(env, import_id)] == [
        (1, "archived"),
        (None, "draft"),
    ]

    await _run(env, import_id)  # the retry

    assert (await _state(env, import_id))["state"] == "accepted"
    pages = await _pages(env, import_id)
    assert [(p[0], p[1]) for p in pages] == [(1, "archived"), (2, "archived"), (3, "archived")]
    created = await _rows(
        env.pg,
        "SELECT count(DISTINCT created_page_id) FROM app.import_page_preview"
        " WHERE imported_file_id = $1",
        UUID(import_id),
    )
    assert created[0][0] == 3


async def test_an_author_who_left_the_organisation_fails_the_import(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    import_id = await _import(env, people)
    await _reviewed(env, import_id)
    assert (await _accept(env, import_id)).status_code == 202
    await _owner_sql(
        env.pg, ORG_B,
        "UPDATE app.membership SET revoked_at = now() WHERE user_id = $1", people["sub-ben"],
    )  # fmt: skip

    await _run(env, import_id)

    [(state, code)] = await _rows(
        env.pg,
        "SELECT state::text, error_code FROM app.imported_file WHERE id = $1",
        UUID(import_id),
    )
    assert (state, code) == ("failed", ErrorCode.FORBIDDEN_ACTION.value)
    assert await _pages(env, import_id) == []
