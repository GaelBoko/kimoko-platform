"""`POST /imports`, `GET /imports/{id}`, `GET /imports/{id}/pages` and the file links, on the real
database and a real MinIO (E7.3a, API-10; R13, INV-1, INV-5, INV-6, INV-10, INV-11, ADR 0047).

Canary: the title and the description of the new document reach neither the journal, the outbox
nor the idempotency store; an import is as absent as an unknown one for who may not see it.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from kimoko.modules.archiving.services.import_results import ImportConversionResults
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _document
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

CANARY = "canari-e73a-titre-prive"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


async def _file(
    pg: KimokoPostgres,
    user: UUID,
    *,
    state: str = "clean",
    role: str = "import_original",
    purpose: str = "import",
    org: UUID = ORG_B,
) -> str:
    """A file as ingestion leaves it: the record and the upload of its creator."""
    file_id = new_id()
    sha256 = file_id.hex * 2
    await _owner_sql(
        pg,
        org,
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, encryption, scan_state, created_by) VALUES ($1, $2, 'working', $3,"
        " $4::text::app.file_role, $5, 2000, $6, 'org_dek', $7::text::app.scan_state, $8)",
        file_id, org, f"{org}/{file_id}", role, DOCX, sha256, state, user,
    )  # fmt: skip
    await _owner_sql(
        pg,
        org,
        "INSERT INTO app.upload (id, organization_id, purpose, filename, announced_media_type,"
        " announced_size, announced_sha256, s3_upload_id, working_key, part_size, file_id,"
        " scan_state, completed_at, expires_at, created_by) VALUES ($1, $2,"
        " $3, 'f', $4, 2000, $5, 's3', $6, 5242880, $7,"
        " $8::text::app.scan_state, now(), now(), $9)",
        new_id(), org, purpose, DOCX, sha256, f"{org}/uploads/{file_id}", file_id, state, user,
    )  # fmt: skip
    return str(file_id)


async def _rows(pg: KimokoPostgres, sql: str, *args: object) -> list[Any]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            return list(await conn.fetch(sql, *args))
    finally:
        await conn.close()


async def _post(
    client: httpx.AsyncClient,
    body: dict[str, Any],
    subject: str = "sub-ben",
    org: UUID = ORG_B,
    key: str | None = None,
) -> httpx.Response:
    headers = _headers(subject, org)
    if key is not None:
        headers["Idempotency-Key"] = key
    return await client.post(f"{PREFIX}/imports", json=body, headers=headers)


async def _get(
    client: httpx.AsyncClient, path: str, subject: str = "sub-ben", org: UUID = ORG_B
) -> httpx.Response:
    return await client.get(f"{PREFIX}{path}", headers=_headers(subject, org))


def _new(file_id: str) -> dict[str, Any]:
    return {"file_id": file_id, "document": {"title": CANARY, "description": CANARY}}


async def _count(pg: KimokoPostgres, table: str) -> int:
    return int((await _rows(pg, f"SELECT count(*) FROM app.{table}"))[0][0])  # noqa: S608


# --- Creation ---------------------------------------------------------------------------------


async def test_an_import_creates_its_document_and_goes_to_conversion(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    pg, client = archive_env.pg, archive_env.client
    file_id = await _file(pg, people["sub-ben"])

    created = await _post(client, _new(file_id))

    assert created.status_code == 202, created.text
    body = created.json()
    assert body["state"] == "converting"
    assert body["original_format"] == DOCX
    assert body["page_count"] is None
    assert body["archived_pages"] == 0
    assert created.headers["location"] == f"{PREFIX}/imports/{body['id']}"
    document = (await _rows(pg, "SELECT origin::text, author_id, state::text FROM app.document"))[0]
    assert (document[0], document[1], document[2]) == (
        "import", people["sub-ben"], "in_construction",
    )  # fmt: skip
    operations = [r[0] for r in await _rows(pg, "SELECT operation FROM app.audit_log")]
    assert "IMPORT_UPLOADED" in operations
    assert "DOCUMENT_CREATED" in operations
    event = (
        await _rows(
            pg,
            "SELECT payload::text FROM app.outbox_event WHERE event_type = 'ImportUploaded'",
        )
    )[0][0]
    assert body["id"] in event
    assert DOCX in event
    for table in ("audit_log", "outbox_event", "idempotency_key"):
        sql = f"SELECT count(*) FROM app.{table} t WHERE t::text LIKE '%{CANARY}%'"  # noqa: S608
        assert (await _rows(pg, sql))[0][0] == 0, table  # INV-6


async def test_an_import_adds_to_the_end_of_an_existing_document(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    pg, client = archive_env.pg, archive_env.client
    document = await _document(client)

    created = await _post(
        client, {"file_id": await _file(pg, people["sub-ben"]), "document_id": document}
    )

    assert created.status_code == 202, created.text
    assert created.json()["document_id"] == document
    assert await _count(pg, "document") == 1  # no new document


async def test_a_replayed_key_gives_the_same_import(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    pg, client = archive_env.pg, archive_env.client
    file_id = await _file(pg, people["sub-ben"])
    key = str(new_id())

    first = await _post(client, _new(file_id), key=key)
    again = await _post(client, _new(file_id), key=key)

    assert again.status_code == 202
    assert again.json()["id"] == first.json()["id"]
    assert await _count(pg, "imported_file") == 1
    assert await _count(pg, "document") == 1


async def test_one_import_at_a_time_per_document(archive_env: ArchiveEnv, people: dict[str, UUID]):
    pg, client = archive_env.pg, archive_env.client
    document = await _document(client)
    first = await _post(
        client, {"file_id": await _file(pg, people["sub-ben"]), "document_id": document}
    )
    assert first.status_code == 202

    second = await _post(
        client, {"file_id": await _file(pg, people["sub-ben"]), "document_id": document}
    )

    assert second.status_code == 409
    assert second.json()["code"] == "IMPORT_IN_PROGRESS"  # R13
    assert await _count(pg, "imported_file") == 1


async def test_a_sealed_document_takes_no_import(archive_env: ArchiveEnv, people: dict[str, UUID]):
    pg, client = archive_env.pg, archive_env.client
    document = await _document(client)
    await _owner_sql(
        pg,
        ORG_B,
        "UPDATE app.document SET state = 'sealed', sealed_at = now(), sealed_by = $2 WHERE id = $1",
        UUID(document),
        people["sub-ben"],
    )

    refused = await _post(
        client, {"file_id": await _file(pg, people["sub-ben"]), "document_id": document}
    )

    assert refused.status_code == 409
    assert refused.json()["code"] == "DOCUMENT_SEALED"  # INV-10
    assert await _count(pg, "imported_file") == 0


async def test_a_file_that_is_not_clean_is_refused_and_leaves_no_document(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    pg, client = archive_env.pg, archive_env.client
    for state in ("pending", "scanning", "infected", "hash_mismatch", "rejected_type"):
        refused = await _post(client, _new(await _file(pg, people["sub-ben"], state=state)))
        assert refused.status_code == 422, refused.text
        assert refused.json()["code"] == "FILE_NOT_CLEAN"  # INV-11
    assert await _count(pg, "document") == 0  # the document was part of the transaction
    assert await _count(pg, "imported_file") == 0


async def test_the_file_must_be_an_import_original_of_the_caller(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    pg, client = archive_env.pg, archive_env.client
    others = await _file(pg, people["sub-ada"])
    block_file = await _file(pg, people["sub-ben"], role="block_file", purpose="block_file")

    for file_id in (str(new_id()), others, block_file):
        refused = await _post(client, _new(file_id))
        assert refused.status_code == 422, refused.text
        assert refused.json()["errors"][0]["field"] == "file_id"
    assert await _count(pg, "document") == 0


async def test_exactly_one_of_a_new_document_or_an_existing_one(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    pg, client = archive_env.pg, archive_env.client
    file_id = await _file(pg, people["sub-ben"])
    document = await _document(client)

    both = await _post(client, _new(file_id) | {"document_id": document})
    neither = await _post(client, {"file_id": file_id})

    assert both.status_code == 422
    assert neither.status_code == 422
    assert await _count(pg, "imported_file") == 0


async def test_rights_to_import(archive_env: ArchiveEnv, people: dict[str, UUID]):
    pg, client = archive_env.pg, archive_env.client
    visitor = await _post(client, _new(await _file(pg, people["sub-eve"])), subject="sub-eve")
    assert visitor.status_code == 403  # `document.import`: author and archivist

    ben_document = await _document(client)
    # Ada is an author, but not of this document: it is not hers to read, so it is absent.
    other = await _post(
        client,
        {"file_id": await _file(pg, people["sub-ada"]), "document_id": ben_document},
        subject="sub-ada",
    )
    assert other.status_code == 404
    abroad = await _post(
        client,
        {"file_id": await _file(pg, people["sub-fay"], org=ORG_C), "document_id": ben_document},
        subject="sub-fay",
        org=ORG_C,
    )
    assert abroad.status_code == 404  # INV-5
    assert await _count(pg, "imported_file") == 0


# --- Reading ----------------------------------------------------------------------------------


async def _converted(
    archive_env: ArchiveEnv, sessions: async_sessionmaker[AsyncSession], import_id: str, pages: int
) -> list[tuple[str, str]]:
    """What the conversion leaves: a whole rendition, then a rendition and a thumbnail per page."""
    pg = archive_env.pg
    user = (await _rows(pg, "SELECT created_by FROM app.imported_file"))[0][0]
    whole = await _file(pg, user, role="import_rendition", purpose="import")
    made = [
        (
            await _file(pg, user, role="import_rendition", purpose="import"),
            await _file(pg, user, role="thumbnail", purpose="import"),
        )
        for _ in range(pages)
    ]
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        assert await ImportConversionResults().converted(
            uow,
            AuditActor.system_actor("system:test"),
            ORG_B,
            UUID(import_id),
            rendition_file_id=UUID(whole),
            engine="fake-1",
            page_rendition_file_ids=[UUID(r) for r, _ in made],
            page_preview_file_ids=[UUID(p) for _, p in made],
        )
    return made


async def test_the_creator_and_an_archivist_read_the_import_and_its_pages(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    pg, client = archive_env.pg, archive_env.client
    created = await _post(client, _new(await _file(pg, people["sub-ben"])))
    import_id = created.json()["id"]

    waiting = await _get(client, f"/imports/{import_id}/pages")
    assert waiting.status_code == 200
    assert waiting.json() == {"items": []}

    made = await _converted(archive_env, sessions, import_id, 2)

    for subject in ("sub-ben", "sub-cleo+mfa"):
        state = await _get(client, f"/imports/{import_id}", subject)
        assert state.status_code == 200, (subject, state.text)
        assert state.json()["state"] == "awaiting_review"
        assert state.json()["page_count"] == 2
        assert state.json()["archived_pages"] == 0
        assert state.json()["conversion_engine"] == "fake-1"
    # An archivist without the second factor does not get in through the role (SEC-01).
    assert (await _get(client, f"/imports/{import_id}", "sub-cleo")).status_code == 403
    pages = (await _get(client, f"/imports/{import_id}/pages", "sub-cleo+mfa")).json()["items"]
    assert [p["index"] for p in pages] == [1, 2]
    first = pages[0]
    assert first["title"] == f"{CANARY} — page 1"  # DOM-10
    assert first["title_is_default"] is True
    assert first["date_precision"] == "undated"
    assert first["date_start"] is None
    assert first["sensitivity"] == "none"
    assert first["author_id"] == str(people["sub-ben"])
    assert first["reviewed"] is False
    assert (first["rendition_file_id"], first["preview_file_id"]) == made[0]

    link = await _get(client, f"/imports/{import_id}/files/{first['preview_file_id']}/download-url")
    assert link.status_code == 200, link.text
    assert link.json()["url"].startswith(f"{PREFIX}/files/content/")


async def test_the_files_of_another_import_or_the_original_are_not_given(
    archive_env: ArchiveEnv, people: dict[str, UUID], sessions: async_sessionmaker[AsyncSession]
):
    pg, client = archive_env.pg, archive_env.client
    original = await _file(pg, people["sub-ben"])
    created = await _post(client, _new(original))
    import_id = created.json()["id"]
    await _converted(archive_env, sessions, import_id, 1)

    for file_id in (original, str(new_id())):
        refused = await _get(client, f"/imports/{import_id}/files/{file_id}/download-url")
        assert refused.status_code == 404


async def test_an_import_is_absent_for_whoever_may_not_see_it(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    pg, client = archive_env.pg, archive_env.client
    created = await _post(client, _new(await _file(pg, people["sub-ben"])))
    import_id = created.json()["id"]

    # Another author, the administrator and a member of another organisation (INV-5).
    for subject, org in (("sub-ada", ORG_B), ("sub-dan", ORG_B), ("sub-fay", ORG_C)):
        for path in (
            f"/imports/{import_id}",
            f"/imports/{import_id}/pages",
            f"/imports/{import_id}/files/{new_id()}/download-url",
        ):
            absent = await _get(client, path, subject, org)
            assert absent.status_code == 404, (subject, path)
            assert CANARY not in absent.text
    assert (await _get(client, f"/imports/{new_id()}")).status_code == 404
