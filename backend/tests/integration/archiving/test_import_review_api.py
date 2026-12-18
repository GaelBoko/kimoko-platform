"""Review of an import: `PATCH /imports/{id}/pages/{index}`, `POST …:review` and `POST …/reject`
on the real database (E7.3b, API-10; R13, INV-1, INV-5, INV-6, INV-12; ADR 0050, H-39).

Canary: the title a page is given reaches neither the journal, the outbox nor the idempotency
store. No page is created by a review or a rejection.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_import_api import (
    _converted,
    _count,
    _file,
    _get,
    _new,
    _post,
    _rows,
)
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

REVIEWER = "canari-e73b-titre-de-revue"


async def _import(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
    pages: int = 2,
) -> str:
    """An import of Ben, converted and waiting for its review."""
    created = await _post(archive_env.client, _new(await _file(archive_env.pg, people["sub-ben"])))
    import_id = str(created.json()["id"])
    await _converted(archive_env, sessions, import_id, pages)
    return import_id


async def _page(
    client: httpx.AsyncClient, import_id: str, index: int = 1, subject: str = "sub-ben"
) -> dict[str, Any]:
    items = (await _get(client, f"/imports/{import_id}/pages", subject)).json()["items"]
    return next(item for item in items if item["index"] == index)


async def _patch(
    client: httpx.AsyncClient,
    import_id: str,
    body: dict[str, Any],
    *,
    index: int = 1,
    etag: str | None = None,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
) -> httpx.Response:
    headers = _headers(subject, org)
    if etag is not None:
        headers["If-Match"] = etag
    return await client.patch(
        f"{PREFIX}/imports/{import_id}/pages/{index}", json=body, headers=headers
    )


async def _review(
    client: httpx.AsyncClient,
    import_id: str,
    index: int = 1,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
) -> httpx.Response:
    return await client.post(
        f"{PREFIX}/imports/{import_id}/pages/{index}:review", headers=_headers(subject, org)
    )


async def _reject(
    client: httpx.AsyncClient,
    import_id: str,
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    key: str | None = None,
) -> httpx.Response:
    headers = _headers(subject, org)
    if key is not None:
        headers["Idempotency-Key"] = key
    return await client.post(f"{PREFIX}/imports/{import_id}/reject", headers=headers)


async def _operations(pg: KimokoPostgres, operation: str) -> list[Any]:
    return await _rows(
        pg, "SELECT details::text FROM app.audit_log WHERE operation = $1 ORDER BY id", operation
    )


# --- Editing ---------------------------------------------------------------------------------


async def test_the_creator_edits_a_page_and_the_review_starts_again(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    pg, client = archive_env.pg, archive_env.client
    import_id = await _import(archive_env, people, sessions)
    page = await _page(client, import_id)
    assert (await _review(client, import_id)).json()["reviewed"] is True
    page = await _page(client, import_id)  # the review changed the ETag

    edited = await _patch(
        client,
        import_id,
        {
            "title": REVIEWER,
            "date": {"start": "1958-03-01", "precision": "month"},
            "sensitivity": "personal_data",
        },
        etag=page["etag"],
    )

    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["title"] == REVIEWER
    assert body["title_is_default"] is False
    assert (body["date_start"], body["date_precision"]) == ("1958-03-01", "month")
    assert body["sensitivity"] == "personal_data"
    assert body["reviewed"] is False  # H-39
    assert edited.headers["etag"] == body["etag"] != page["etag"]
    assert (await _page(client, import_id))["etag"] == body["etag"]
    assert (await _page(client, import_id, 2))["title_is_default"] is True  # the other is intact
    logged = await _operations(pg, "IMPORT_PAGE_EDITED")
    assert len(logged) == 1
    assert "title" in logged[0][0]  # the name of the field
    assert REVIEWER not in logged[0][0]  # never its content (INV-6)
    for table in ("audit_log", "outbox_event", "idempotency_key"):
        sql = f"SELECT count(*) FROM app.{table} t WHERE t::text LIKE '%{REVIEWER}%'"  # noqa: S608
        assert (await _rows(pg, sql))[0][0] == 0, table


async def test_null_gives_back_the_defaults(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    client = archive_env.client
    import_id = await _import(archive_env, people, sessions)
    page = await _page(client, import_id)
    first = await _patch(
        client,
        import_id,
        {"title": "Un titre", "date": {"start": "1958-01-01", "precision": "year"}},
        etag=page["etag"],
    )

    again = await _patch(
        client, import_id, {"title": None, "date": None}, etag=first.json()["etag"]
    )

    assert again.status_code == 200, again.text
    assert again.json()["title_is_default"] is True
    assert (again.json()["date_start"], again.json()["date_precision"]) == (None, "undated")


async def test_an_edit_that_changes_nothing_writes_nothing(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    pg, client = archive_env.pg, archive_env.client
    import_id = await _import(archive_env, people, sessions)
    await _review(client, import_id)
    page = await _page(client, import_id)

    same = await _patch(client, import_id, {"sensitivity": "none"}, etag=page["etag"])

    assert same.status_code == 200
    assert same.json()["reviewed"] is True  # still checked: nothing changed
    assert same.json()["etag"] == page["etag"]
    assert await _operations(pg, "IMPORT_PAGE_EDITED") == []


async def test_if_match_is_required_and_checked(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    client = archive_env.client
    import_id = await _import(archive_env, people, sessions)
    page = await _page(client, import_id)

    assert (await _patch(client, import_id, {"title": "a"})).status_code == 428
    stale = await _patch(client, import_id, {"title": "a"}, etag='"0000"')
    assert stale.status_code == 412
    assert stale.json()["code"] == "VERSION_CONFLICT"
    assert stale.json()["server_version"] == page["etag"]
    assert (await _page(client, import_id))["title_is_default"] is True  # nothing was written


async def test_a_review_in_between_makes_an_edit_stale(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    client = archive_env.client
    import_id = await _import(archive_env, people, sessions)
    page = await _page(client, import_id)
    await _review(client, import_id)

    crossed = await _patch(client, import_id, {"title": "a"}, etag=page["etag"])

    assert crossed.status_code == 412


async def test_invalid_metadata_is_refused_and_sacred_never_goes_through(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    client = archive_env.client
    import_id = await _import(archive_env, people, sessions)
    etag = (await _page(client, import_id))["etag"]

    sacred = await _patch(client, import_id, {"sensitivity": "sacred"}, etag=etag)
    assert sacred.status_code == 422
    assert sacred.json()["errors"][0]["field"] == "sensitivity"
    assert sacred.json()["errors"][0]["code"] == "SACRED_NOT_ALLOWED"  # INV-12
    for body in (
        {"sensitivity": "unknown"},
        {"sensitivity": None},
        {"date": {"precision": "day"}},  # a start is needed
        {"date": {"start": "1958-03-02", "end": "1958-03-01", "precision": "day"}},
        {"date": {"start": "1958-03-01", "precision": "undated"}},
        {"title": "x" * 501},
        {"unknown": 1},
    ):
        refused = await _patch(client, import_id, body, etag=etag)
        assert refused.status_code == 422, (body, refused.text)
    page = await _page(client, import_id)
    assert (page["sensitivity"], page["etag"]) == ("none", etag)  # nothing was written


async def test_an_unknown_page_is_absent(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    client = archive_env.client
    import_id = await _import(archive_env, people, sessions, pages=1)

    assert (await _patch(client, import_id, {"title": "a"}, index=9, etag='"x"')).status_code == 404
    assert (await _review(client, import_id, 9)).status_code == 404


# --- Review ----------------------------------------------------------------------------------


async def test_a_page_is_marked_as_reviewed_once(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    pg, client = archive_env.pg, archive_env.client
    import_id = await _import(archive_env, people, sessions)

    first = await _review(client, import_id)
    again = await _review(client, import_id)

    assert first.status_code == again.status_code == 200
    assert again.json()["reviewed"] is True
    assert (await _page(client, import_id, 2))["reviewed"] is False
    assert len(await _operations(pg, "IMPORT_PAGE_REVIEWED")) == 1  # the replay journals nothing


# --- Rights and states -----------------------------------------------------------------------


async def test_only_the_creator_writes(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    pg, client = archive_env.pg, archive_env.client
    import_id = await _import(archive_env, people, sessions)
    etag = (await _page(client, import_id))["etag"]

    # An archivist reads the import but does not write (403); a visitor has no right at all.
    assert (
        await _patch(client, import_id, {"title": "a"}, etag=etag, subject="sub-cleo+mfa")
    ).status_code == 403
    assert (await _review(client, import_id, subject="sub-cleo+mfa")).status_code == 403
    assert (await _reject(client, import_id, subject="sub-cleo+mfa")).status_code == 403
    assert (
        await _patch(client, import_id, {"title": "a"}, etag=etag, subject="sub-eve")
    ).status_code == 403
    # The administrator holds no right on imports: `403` whatever the import, so nothing leaks.
    assert (
        await _patch(client, import_id, {"title": "a"}, etag=etag, subject="sub-dan")
    ).status_code == 403
    assert (await _review(client, import_id, subject="sub-dan")).status_code == 403
    assert (await _reject(client, import_id, subject="sub-dan")).status_code == 403
    # An author who is not the creator and another organisation do not see it (INV-5).
    for subject, org in (("sub-ada", ORG_B), ("sub-fay", ORG_C)):
        assert (
            await _patch(client, import_id, {"title": "a"}, etag=etag, subject=subject, org=org)
        ).status_code == 404, subject
        assert (await _review(client, import_id, subject=subject, org=org)).status_code == 404
        assert (await _reject(client, import_id, subject=subject, org=org)).status_code == 404
    assert (await _page(client, import_id))["etag"] == etag
    state = await _get(client, f"/imports/{import_id}")
    assert state.json()["state"] == "awaiting_review"
    assert await _operations(pg, "IMPORT_REJECTED") == []


async def test_a_page_is_reviewed_only_while_the_import_awaits_review(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    pg, client = archive_env.pg, archive_env.client
    created = await _post(client, _new(await _file(pg, people["sub-ben"])))
    import_id = created.json()["id"]  # still `converting`

    for response in (
        await _patch(client, import_id, {"title": "a"}, etag='"x"'),
        await _review(client, import_id),
        await _reject(client, import_id),
    ):
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "IMPORT_NOT_REVIEWABLE"
    assert (await _get(client, f"/imports/{import_id}")).json()["state"] == "converting"


# --- Rejection -------------------------------------------------------------------------------


async def test_a_rejected_import_creates_no_page_and_frees_the_document(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    pg, client = archive_env.pg, archive_env.client
    import_id = await _import(archive_env, people, sessions)
    document_id = (await _get(client, f"/imports/{import_id}")).json()["document_id"]
    await _review(client, import_id)

    rejected = await _reject(client, import_id)

    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["state"] == "rejected"
    assert rejected.json()["archived_pages"] == 0
    assert await _count(pg, "page") == 0  # INV-1: a rejection archives nothing
    document = (await _rows(pg, "SELECT state::text FROM app.document"))[0]
    assert document[0] == "in_construction"
    assert len(await _operations(pg, "IMPORT_REJECTED")) == 1
    # The review is over, and another import may come (R13).
    assert (await _review(client, import_id)).status_code == 409
    again = await _post(
        client, {"file_id": await _file(pg, people["sub-ben"]), "document_id": document_id}
    )
    assert again.status_code == 202, again.text
    assert (await _reject(client, import_id)).status_code == 409  # not twice


async def test_a_replayed_key_rejects_once(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    pg, client = archive_env.pg, archive_env.client
    import_id = await _import(archive_env, people, sessions)
    key = str(new_id())

    first = await _reject(client, import_id, key=key)
    again = await _reject(client, import_id, key=key)

    assert first.status_code == again.status_code == 200
    assert again.json() == first.json()
    assert len(await _operations(pg, "IMPORT_REJECTED")) == 1
