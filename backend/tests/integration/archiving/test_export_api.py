"""`POST /documents/{id}/exports`, `GET /exports/{id}`, the job and the download, on the real
database and a real MinIO (E13.4b, ADR 0093; INV-1, INV-4, INV-5, INV-6, INV-11, H-02).

The job is run as the worker runs it; `verify_export.py` is run as a person runs it, from the
package itself, by another Python process.
"""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import asyncio
import io
import json
import subprocess
import sys
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import httpx
import pytest

from kimoko.core import clock
from kimoko.core.config import WorkerSettings
from kimoko.core.handlers import run_handler
from kimoko.core.ids import new_id
from kimoko.core.jobs import JobResources
from kimoko.main_api import PREFIX
from kimoko.modules.archiving import handlers
from kimoko.modules.archiving.events import ExportRequested
from kimoko.modules.archiving.services import export_build
from kimoko.modules.storage.api import Bucket, FileRole
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.integration.archiving.test_page_sealer import _working_file
from tests.integration.archiving.test_withdrawal_api import (
    ADMIN,
    ARCHIVIST,
    NOTICE,
    _act,
    _ask,
)
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_consents_api import _record
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

WITHDRAWN = "canari-e134b-page-retiree"
DRAFT = "canari-e134b-brouillon"


async def request(
    env: ArchiveEnv, document: str, subject: str = "sub-ben", org: UUID = ORG_B, key: str = ""
) -> httpx.Response:
    headers = _headers(subject, org) | {"Idempotency-Key": key or str(new_id())}
    return await env.client.post(f"{PREFIX}/documents/{document}/exports", headers=headers)


async def read(
    env: ArchiveEnv, export: str, subject: str = "sub-ben", org: UUID = ORG_B
) -> httpx.Response:
    return await env.client.get(f"{PREFIX}/exports/{export}", headers=_headers(subject, org))


async def work(env: ArchiveEnv, monkeypatch: pytest.MonkeyPatch) -> int:
    """Run every export asked for and not handled yet; how many ran."""
    monkeypatch.setattr(handlers, "object_store", lambda _: env.store)
    monkeypatch.setattr(handlers, "key_provider", lambda _: env.provider)
    ran = 0
    for event in await env.rows(
        "SELECT id FROM app.outbox_event WHERE event_type = 'ExportRequested' ORDER BY occurred_at"
    ):
        ran += await run_handler(
            env.sessions,
            handler="archiving.on_export_requested",
            event=ExportRequested,
            body=handlers.on_export_requested,
            event_id=str(event["id"]),
            event_type=ExportRequested.event_type,
            organization_id=str(ORG_B),
            resources=JobResources(env.sessions, settings=cast(WorkerSettings, object())),
        )
    return ran


async def ready(
    env: ArchiveEnv, monkeypatch: pytest.MonkeyPatch, document: str, subject: str = "sub-ben"
) -> dict[str, Any]:
    asked = await request(env, document, subject)
    assert asked.status_code == 202, asked.text
    assert await work(env, monkeypatch) == 1
    found = (await read(env, asked.json()["id"], subject)).json()
    assert found["state"] == "ready", found
    return cast("dict[str, Any]", found)


async def _journal(env: ArchiveEnv, export: str) -> list[tuple[str, dict[str, Any]]]:
    rows = await env.rows(
        "SELECT operation, details::text AS d FROM app.audit_log WHERE object_id = $1 ORDER BY seq",
        UUID(export),
    )
    return [(r["operation"], json.loads(r["d"])) for r in rows]


async def test_an_export_is_built_checked_and_verified_outside_the_platform(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env, ben = archive_env, people["sub-ben"]
    image, proof = b"PNG" + new_id().bytes, b"%PDF preuve " + new_id().bytes
    stored: Any = env  # `store` and `provider` are all `_working_file` reads
    files = [
        await _working_file(
            stored,
            env.sessions,
            env.pg,
            ben,
            data,
            media_type=media,
            role=role,
            extension=ext,
            purpose=role.value,
        )
        for data, media, role, ext in (
            (image, "image/png", FileRole.BLOCK_FILE, "png"),
            (proof, "application/pdf", FileRole.CONSENT_PROOF, "pdf"),
        )
    ]
    blocks = [_text("Un texte."), {"type": "image", "file_id": str(files[0]), "language": "ln"}]
    document, page = await env.complete_page(blocks=blocks)
    consent = await _record(env.client, page_id=page, proof_file_id=str(files[1]))
    assert consent.status_code == 201, consent.text
    done = await env.archive(page, (await env.preview(page))["archive_token"])
    assert done.status_code == 200, done.text
    _, gone = await env.seal_one(document, blocks=[_text(WITHDRAWN)])
    asked = (await _ask(env, gone)).json()["id"]
    for seat in (ADMIN, ARCHIVIST):
        assert (await _act(env, asked, "approve", seat)).status_code == 200
    await env.complete_page(document, blocks=[_text(DRAFT)])

    export = await ready(env, monkeypatch, document)
    assert export["error_code"] is None
    assert await work(env, monkeypatch) == 0  # the event is applied once

    got = await env.client.get(export["download"]["url"])  # no session: the link is enough
    assert got.status_code == 200
    assert got.headers["content-type"] == "application/zip"
    assert got.headers["content-disposition"].startswith("attachment")
    assert len(got.content) == export["size_bytes"] == int(got.headers["content-length"])

    package = tmp_path / "export.zip"
    package.write_bytes(got.content)
    with zipfile.ZipFile(io.BytesIO(got.content)) as bag:
        content = {name: bag.read(name) for name in bag.namelist()}
        bag.extract("verify_export.py", tmp_path)
    checked = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-I", str(tmp_path / "verify_export.py"), str(package)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert content["data/pages/0001/blocks/02.png"] == image
    assert content[f"data/pages/0001/consents/{consent.json()['id']}.pdf"] == proof
    index = json.loads(content["index.json"])
    assert [p["state"] for p in index["pages"]] == ["archived", "withdrawn"]
    assert index["pages"][1]["public_notice"] == NOTICE  # C3: a tombstone, no file
    assert not [name for name in content if name.startswith("data/pages/0002")]
    for canary in (WITHDRAWN, DRAFT):
        assert not [name for name, data in content.items() if canary.encode() in data]

    # At rest: encrypted. In the journal: identifiers only (INV-6).
    ((key,),) = [
        tuple(r)
        for r in await env.rows(
            "SELECT object_key FROM app.file_object WHERE role = 'export_package'"
        )
    ]
    at_rest = b"".join([c async for c in env.store.get_stream(Bucket.WORKING, key)])
    assert at_rest[:4] == b"KMKE"
    assert b"bagit" not in at_rest
    assert await _journal(env, export["id"]) == [("EXPORT_CREATED", {"document_id": document})]
    accessed = await env.rows(
        "SELECT 1 FROM app.audit_log WHERE operation = 'FILE_ACCESSED'"
        " AND details->>'role' = 'export_package'"
    )
    assert len(accessed) == 1


async def test_who_may_ask_and_one_export_at_a_time(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = archive_env
    document, _ = await env.seal_one()
    draft, _ = await env.complete_page()
    assert (await request(env, document, "sub-ada")).status_code == 403  # reads it, not hers
    assert (await request(env, document, "sub-fay", ORG_C)).status_code == 404
    assert (await request(env, draft, ARCHIVIST)).status_code == 404  # in construction (DOM-12)
    refused = await request(env, draft)
    assert (refused.status_code, refused.json()["code"]) == (409, "NO_ARCHIVED_PAGE")

    first = await request(env, document, key="export-cle-1")
    assert first.status_code == 202
    assert first.headers["location"] == f"{PREFIX}/exports/{first.json()['id']}"
    assert first.json()["state"] == "requested"
    assert first.json()["download"] is None
    again = await request(env, document, key="export-cle-1")
    assert again.json() == first.json()
    second = await request(env, document)
    assert (second.status_code, second.json()["code"]) == (409, "EXPORT_IN_PROGRESS")
    other = await request(env, document, ARCHIVIST)  # another requester has their own
    assert other.status_code == 202, other.text
    assert await work(env, monkeypatch) == 2
    assert (await read(env, other.json()["id"], ARCHIVIST)).json()["state"] == "ready"


async def test_altered_content_or_too_much_of_it_never_gives_a_ready_export(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = archive_env
    document, _ = await env.seal_one()

    async def outcome() -> dict[str, Any]:
        asked = (await request(env, document)).json()["id"]
        assert await work(env, monkeypatch) == 1
        found = (await read(env, asked)).json()
        assert (found["state"], found["download"]) == ("failed", None)
        assert await _journal(env, asked) == [
            ("EXPORT_CREATED", {"document_id": document}),
            ("EXPORT_FAILED", {"document_id": document, "error_code": found["error_code"]}),
        ]
        key = f"{ORG_B}/{document}/{asked}/export_package.zip"
        assert await env.store.head(Bucket.WORKING, key) is None
        return cast("dict[str, Any]", found)

    with monkeypatch.context() as patch:  # the text read is not the one that was sealed
        patch.setattr(export_build, "text_content_form", lambda *_: b"{}")
        assert (await outcome())["error_code"] == "EXPORT_INTEGRITY_FAILED"
    with monkeypatch.context() as patch:  # INV-11: the verifier has the last word
        patch.setattr(export_build.verify_export, "verify", lambda _: ["a problem"])
        assert (await outcome())["error_code"] == "EXPORT_INTEGRITY_FAILED"
    await _owner_sql(
        env.pg,
        ORG_B,
        "UPDATE app.organization SET settings = '{\"export.max_bytes\": 10}' WHERE id = $1",
        ORG_B,
    )
    assert (await outcome())["error_code"] == "EXPORT_TOO_LARGE"


async def test_the_link_dies_with_its_minute_the_right_and_the_export(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = archive_env
    document, _ = await env.seal_one()
    export = await ready(env, monkeypatch, document)
    url = export["download"]["url"]
    assert (await env.client.get(url)).status_code == 200
    assert (await env.client.get(url[:-4] + "AAAA")).status_code == 404

    now = clock.now()
    with clock.use_clock(clock.FrozenClock(now + timedelta(seconds=62))):
        assert (await env.client.get(url)).status_code == 404
    with clock.use_clock(clock.FrozenClock(now + timedelta(days=8))):
        late = (await read(env, export["id"])).json()
        assert (late["state"], late["download"]) == ("expired", None)

    await _owner_sql(
        env.pg,
        ORG_B,
        "UPDATE app.membership SET revoked_at = now() WHERE user_id = $1",
        people["sub-ben"],
    )
    assert (await env.client.get(url)).status_code == 404


async def test_a_page_withdrawn_during_the_build_never_leaves(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """H-02: the content was already read; the job starts again and exports a tombstone."""
    env = archive_env
    document, _ = await env.seal_one()
    _, gone = await env.seal_one(document, blocks=[_text(WITHDRAWN)])
    asked = (await request(env, document)).json()["id"]
    verify = export_build.ExportBuilder._verify

    async def withdraw_meanwhile(self: Any, dek: bytes, key: str, size: int) -> None:
        await verify(self, dek, key, size)
        withdrawal = (await _ask(env, gone)).json()["id"]
        for seat in (ADMIN, ARCHIVIST):
            assert (await _act(env, withdrawal, "approve", seat)).status_code == 200

    with monkeypatch.context() as patch:
        patch.setattr(export_build.ExportBuilder, "_verify", withdraw_meanwhile)
        with pytest.raises(export_build.PagesChangedError):
            await work(env, monkeypatch)
    assert (await read(env, asked)).json()["state"] == "requested"
    assert await work(env, monkeypatch) == 1
    export = (await read(env, asked)).json()
    assert export["state"] == "ready"
    package = await env.client.get(export["download"]["url"])
    with zipfile.ZipFile(io.BytesIO(package.content)) as bag:
        assert not [n for n in bag.namelist() if n.startswith("data/pages/0002")]
        assert WITHDRAWN.encode() not in b"".join(bag.read(n) for n in bag.namelist())
