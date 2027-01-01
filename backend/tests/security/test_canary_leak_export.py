# ruff: noqa: F811  (fixtures imported by name)
"""An export is for its requester: nothing of it, nor of the document, reaches anybody else
(E13.4b, ADR 0093; INV-4, INV-5, INV-6, INV-9).

Ben exports a document whose text and title are canaries. Ada (author of the same organisation),
the archivist, the administrator and Fay (another organisation) get the very `404` of an export
that does not exist; the canaries are in no response, no journal entry, no event, no log.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from structlog.testing import capture_logs

from kimoko.core.ids import new_id
from tests.fixtures.archive_api import (  # noqa: F401
    TITLE_CANARY,
    ArchiveEnv,
    archive_env,
    client,
    people,
)
from tests.integration.archiving.test_export_api import read, ready, request
from tests.integration.archiving.test_export_end import revoke, withdraw
from tests.integration.documents.test_blocks_api import _text
from tests.integration.identity.test_me_api import ORG_B, ORG_C

pytestmark = pytest.mark.docker

CANARY = "canari-e134b-export-prive"
OTHERS = (
    ("sub-ada", ORG_B),
    ("sub-eve", ORG_B),
    ("sub-cleo+mfa", ORG_B),
    ("sub-dan+mfa", ORG_B),
    ("sub-fay", ORG_C),
)


async def test_an_export_reaches_its_requester_only(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    env = archive_env
    with capture_logs() as logs:
        document, _ = await env.seal_one(blocks=[_text(CANARY)])
        export = await ready(env, monkeypatch, document)
        said = [str(export)]
        for subject, org in OTHERS:
            theirs = await read(env, export["id"], subject, org)
            unknown = await read(env, str(new_id()), subject, org)
            assert theirs.status_code == unknown.status_code == 404
            assert theirs.json()["code"] == unknown.json()["code"] == "NOT_FOUND"
            said.append(theirs.text)
        foreign = await request(env, document, "sub-fay", ORG_C)
        assert foreign.status_code == 404
        said.append(foreign.text)
        # Under her own organisation, the header of B does not help Fay (INV-5).
        assert (await read(env, export["id"], "sub-fay", ORG_B)).status_code in (403, 404)
        assert (await env.client.get(export["download"]["url"])).status_code == 200

    for table in ("audit_log", "outbox_event", "document_export"):
        said += [str(r[0]) for r in await env.rows(f"SELECT t::text FROM app.{table} t")]  # noqa: S608
    said.append(str(logs))
    for text in said:
        assert CANARY not in text
        assert TITLE_CANARY not in text


async def test_the_end_of_an_export_says_nothing_of_its_content(
    archive_env: ArchiveEnv, people: dict[str, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """E13.4b2: a revoked export gives its requester no content, and everybody else a `404`."""
    env = archive_env
    with capture_logs() as logs:
        document, _ = await env.seal_one()
        _, page = await env.seal_one(document, blocks=[_text(CANARY)])
        export = await ready(env, monkeypatch, document)
        await withdraw(env, page)
        assert await revoke(env, monkeypatch) == 1
        own = await read(env, export["id"])
        assert own.json()["state"] == "revoked"
        link = await env.client.get(export["download"]["url"])
        assert link.status_code == 404
        said = [own.text, link.text]
        for subject, org in OTHERS:
            theirs = await read(env, export["id"], subject, org)
            assert theirs.status_code == 404
            said.append(theirs.text)
    for table in ("audit_log", "outbox_event", "document_export"):
        said += [str(r[0]) for r in await env.rows(f"SELECT t::text FROM app.{table} t")]  # noqa: S608
    said.append(str(logs))
    for text in said:
        assert CANARY not in text
        assert TITLE_CANARY not in text
