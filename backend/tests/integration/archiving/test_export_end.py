"""The end of an export on the real database and a real MinIO: expiry, revocation after the
withdrawal of a page, request given up (E13.4b2, ADR 0093 §11; H-02, INV-4, INV-5, INV-6)."""

# ruff: noqa: F811 - the imported fixtures are the parameters of the tests

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, cast
from uuid import UUID

import pytest

from kimoko.core import clock
from kimoko.core.config import WorkerSettings
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.handlers import run_handler
from kimoko.core.jobs import JobResources
from kimoko.modules.archiving import handlers
from kimoko.modules.archiving.events import PageWithdrawn
from kimoko.modules.archiving.repositories import exports
from kimoko.modules.archiving.services.export_end import ExportEnd
from kimoko.modules.storage.api import Bucket
from tests.fixtures.archive_api import ArchiveEnv, archive_env, client, people  # noqa: F401
from tests.integration.archiving.test_export_api import _journal, read, ready, request, work
from tests.integration.archiving.test_withdrawal_api import ADMIN, ARCHIVIST, _act, _ask
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.identity.test_me_api import ORG_B, ORG_C

pytestmark = pytest.mark.docker


@contextmanager
def at(instant: datetime) -> Iterator[None]:
    with clock.use_clock(clock.FrozenClock(instant)):
        yield


async def withdraw(env: ArchiveEnv, page: str, **body: Any) -> str:
    asked = (await _ask(env, page, **body)).json()["id"]
    for seat in (ADMIN, ARCHIVIST):
        assert (await _act(env, asked, "approve", seat)).status_code == 200
    return cast(str, asked)


async def revoke(env: ArchiveEnv, monkeypatch: pytest.MonkeyPatch) -> int:
    """Run `archiving.on_page_withdrawn` for every withdrawal; how many were not handled yet."""
    monkeypatch.setattr(handlers, "object_store", lambda _: env.store)
    ran = 0
    for event in await env.rows(
        "SELECT id FROM app.outbox_event WHERE event_type = 'PageWithdrawn'"
    ):
        ran += await run_handler(
            env.sessions,
            handler="archiving.on_page_withdrawn",
            event=PageWithdrawn,
            body=handlers.on_page_withdrawn,
            event_id=str(event["id"]),
            event_type=PageWithdrawn.event_type,
            organization_id=str(ORG_B),
            resources=JobResources(env.sessions, settings=cast(WorkerSettings, object())),
        )
    return ran


async def purged(env: ArchiveEnv, export: str) -> bool:
    """Object gone and record marked: both or neither."""
    (row,) = await env.rows(
        "SELECT f.object_key, f.purged_at IS NOT NULL AS marked FROM app.document_export e"
        " JOIN app.file_object f ON f.id = e.file_id WHERE e.id = $1",
        UUID(export),
    )
    gone = await env.store.head(Bucket.WORKING, row["object_key"]) is None
    assert gone == row["marked"]
    return gone


async def test_an_export_past_its_time_expires_once(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = archive_env
    document, _ = await env.seal_one()
    export = (await ready(env, monkeypatch, document))["id"]
    end = ExportEnd(env.sessions, env.store)
    due = datetime.fromisoformat((await read(env, export)).json()["expires_at"])

    with at(due - timedelta(seconds=10)):  # the last link is given just in time
        await end.run([ORG_B])
        found = (await read(env, export)).json()
        assert found["state"] == "ready"
    with at(due + timedelta(seconds=1)):
        await end.run([ORG_C])  # another organisation: nothing of this one moves (INV-5)
        assert not await purged(env, export)
        await end.run([ORG_B])
        await end.run([ORG_B])
        gone = (await read(env, export)).json()
        assert (gone["state"], gone["download"]) == ("expired", None)
        assert (await env.client.get(found["download"]["url"])).status_code == 404
    assert await purged(env, export)
    assert await _journal(env, export) == [
        ("EXPORT_CREATED", {"document_id": document}),
        ("EXPORT_EXPIRED", {"document_id": document, "expires_at": due.isoformat()}),
    ]


@pytest.mark.parametrize("crypto_shred", [False, True])
async def test_a_withdrawn_page_revokes_every_ready_export_of_its_document(
    archive_env: ArchiveEnv,
    people: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
    crypto_shred: bool,
) -> None:
    env = archive_env
    document, _ = await env.seal_one()
    _, page = await env.seal_one(document)
    other, _ = await env.seal_one()
    mine = await ready(env, monkeypatch, document)
    archivists = await ready(env, monkeypatch, document, ARCHIVIST)
    elsewhere = await ready(env, monkeypatch, other)

    now = clock.now()
    with at(now):  # the minute of the link does not pass: only the revocation refuses it
        url = (await read(env, mine["id"])).json()["download"]["url"]
    reason = {"reason_code": "personal_data", "crypto_shred": crypto_shred}
    withdrawal = await withdraw(env, page, **reason)
    assert await revoke(env, monkeypatch) == 1
    assert await revoke(env, monkeypatch) == 0  # the event is applied once
    with at(now):
        assert (await env.client.get(url)).status_code == 404

    details = {"document_id": document, "page_id": page, "withdrawal_id": withdrawal}
    for export, subject in ((mine["id"], "sub-ben"), (archivists["id"], ARCHIVIST)):
        found = (await read(env, export, subject)).json()
        assert (found["state"], found["download"]) == ("revoked", None)
        assert await purged(env, export)
        assert (await _journal(env, export))[1:] == [("EXPORT_REVOKED", details)]
    assert (await read(env, elsewhere["id"])).json()["state"] == "ready"
    assert not await purged(env, elsewhere["id"])
    again = await ready(env, monkeypatch, document)  # with a tombstone for the page
    assert again["id"] != mine["id"]


async def test_a_store_that_fails_never_keeps_an_export_downloadable(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = archive_env
    document, _ = await env.seal_one()
    _, page = await env.seal_one(document)
    export = (await ready(env, monkeypatch, document))["id"]
    await withdraw(env, page)

    async def refuse(*_: object) -> None:
        raise ConnectionError

    with monkeypatch.context() as patch:
        patch.setattr(env.store, "delete", refuse)
        assert await revoke(env, patch) == 1
    assert (await read(env, export)).json()["state"] == "revoked"
    assert not await purged(env, export)
    await ExportEnd(env.sessions, env.store).run([ORG_B])  # the daily task finishes the work
    assert await purged(env, export)
    assert len(await _journal(env, export)) == 2


async def test_a_request_never_built_is_given_up_and_may_be_asked_again(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = archive_env
    document, _ = await env.seal_one()
    stuck = (await request(env, document)).json()["id"]
    end = ExportEnd(env.sessions, env.store)
    now = clock.now()

    with at(now + timedelta(hours=23)):
        await end.run([ORG_B])
        assert (await request(env, document)).json()["code"] == "EXPORT_IN_PROGRESS"
    await _owner_sql(
        env.pg,
        ORG_B,
        "UPDATE app.organization SET settings = '{\"export.request_timeout_hours\": 2}'"
        " WHERE id = $1",
        ORG_B,
    )
    with at(now + timedelta(hours=3)):
        async with UnitOfWork(env.sessions, DbScope.for_organization(ORG_B)) as uow:
            await exports.read(uow.session, ORG_B, UUID(stuck), lock=True)  # a build is running
            await asyncio.wait_for(end.run([ORG_B]), 20)
        assert (await read(env, stuck)).json()["state"] == "requested"
        await end.run([ORG_B])
    found = (await read(env, stuck)).json()
    assert (found["state"], found["error_code"]) == ("failed", "EXPORT_TIMED_OUT")
    assert (await _journal(env, stuck))[1:] == [
        ("EXPORT_FAILED", {"document_id": document, "error_code": "EXPORT_TIMED_OUT"})
    ]

    again = await request(env, document)
    assert again.status_code == 202, again.text
    assert await work(env, monkeypatch) == 2  # the late job of the first one changes nothing
    assert (await read(env, stuck)).json()["state"] == "failed"
    assert (await read(env, again.json()["id"])).json()["state"] == "ready"
