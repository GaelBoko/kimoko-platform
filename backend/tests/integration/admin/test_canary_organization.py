# ruff: noqa: F811  (the `archive_env` fixture is imported by name)
"""The canary organisation of `kimoko bootstrap-canary` (E11.8, SEC-19, ADR 0082).

Real database, rights, encryption, object store and seal (`archive_env`); the PDF/A renderer and
validator are the doubles of the archiving tests. Run twice, the service adds nothing; the canary
strings stay in the content and never reach the journal (CLAUDE.md §3).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest

from kimoko.modules.admin.api import CANARY_WORD, CanaryOrganizationService, CanaryRequest
from kimoko.modules.archiving.api import PageArchiveService, PageSealer
from kimoko.modules.identity.api import MainOrganizationMissingError
from kimoko.modules.storage.api import FileDownloads, OrganizationKeys
from tests.fixtures.archive_api import ArchiveEnv, archive_env  # noqa: F401
from tests.fixtures.identity import MAIN_ORG, owner_connection
from tests.fixtures.postgres import KimokoPostgres

pytestmark = pytest.mark.docker

REQUEST = CanaryRequest(slug="canari", name="Organisation canari")


def canary_service(env: ArchiveEnv) -> CanaryOrganizationService:
    """The real service, with the archiving of `archive_env` (real store, keys and seal)."""
    keys = OrganizationKeys(env.provider)
    archive = PageArchiveService(
        env.sessions,
        store=env.store,
        keys=keys,
        downloads=FileDownloads(env.store, keys),
        renderer=env.renderer,  # type: ignore[arg-type]
        validator=env.validator,  # type: ignore[arg-type]
        tokens=None,
        sealer=PageSealer(
            store=env.store, provider=env.provider, software_version="0.1.0", renderer="test"
        ),
        max_page_bytes=1_000_000,
        timeout_seconds=5,
    )
    return CanaryOrganizationService(env.sessions, archive)


async def _rows(pg: KimokoPostgres, org: UUID, sql: str, *args: object) -> list[Any]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
            return list(await conn.fetch(sql, *args))
    finally:
        await conn.close()


async def test_the_canary_organisation_holds_a_private_document_never_published(
    archive_env: ArchiveEnv,
):
    pg = archive_env.pg
    result = await canary_service(archive_env).run(REQUEST)

    assert result.organization_created
    assert result.document_created
    assert result.archived_page_id is not None
    assert result.draft_page_id is not None
    org = result.organization_id
    (organization,) = await _rows(
        pg, org, "SELECT slug, name, is_main, hosting_country FROM app.organization WHERE id = $1",
        org,
    )  # fmt: skip
    assert dict(organization) == {
        "slug": "canari",
        "name": "Organisation canari",
        "is_main": False,
        "hosting_country": "CG",  # the main organisation's
    }
    # The author: no identity account can sign in as `canary:canari`; author of the canary
    # organisation, visitor of the main one (✅).
    (user,) = await _rows(
        pg, org, "SELECT keycloak_sub, email FROM app.app_user WHERE id = $1", result.user_id
    )
    assert dict(user) == {"keycloak_sub": "canary:canari", "email": "canary@canari.invalid"}
    for scope, expected in ((org, ["author"]), (MAIN_ORG, ["visitor"])):
        roles = await _rows(
            pg, scope,
            "SELECT r.role_code FROM app.membership m JOIN app.membership_role r"
            " ON r.membership_id = m.id WHERE m.user_id = $1 AND m.organization_id = $2",
            result.user_id, scope,
        )  # fmt: skip
        assert [r[0] for r in roles] == expected

    (document,) = await _rows(
        pg, org,
        "SELECT slug, title, description, internal_visibility, state::text, author_id"
        " FROM app.document WHERE id = $1",
        result.document_id,
    )  # fmt: skip
    assert document["slug"] == "canari"
    assert document["internal_visibility"] == "restricted"  # H-21
    assert document["author_id"] == result.user_id
    assert CANARY_WORD in document["title"]
    assert CANARY_WORD in document["description"]

    pages = await _rows(
        pg, org,
        "SELECT p.id, p.state::text AS state, p.number, p.title, p.sealed_hash,"
        " EXISTS (SELECT 1 FROM app.page_seal s WHERE s.page_id = p.id) AS sealed,"
        " string_agg(b.text_plain, ' ') AS text FROM app.page p"
        " JOIN app.block b ON b.page_id = p.id"
        " WHERE p.document_id = $1 GROUP BY p.id ORDER BY p.number NULLS LAST",
        result.document_id,
    )  # fmt: skip
    assert [(p["id"], p["state"], p["number"]) for p in pages] == [
        (result.archived_page_id, "archived", 1),
        (result.draft_page_id, "draft", None),
    ]
    assert pages[0]["sealed_hash"] is not None
    assert pages[0]["sealed"]
    assert pages[1]["sealed_hash"] is None
    assert not pages[1]["sealed"]
    for page in pages:
        assert CANARY_WORD in page["title"]
        assert CANARY_WORD in page["text"]

    # Nothing is asked to be published.
    assert await _rows(pg, org, "SELECT id FROM app.publication_request") == []

    journal = await _rows(
        pg, org, "SELECT operation FROM app.audit_log WHERE organization_id = $1 ORDER BY seq", org
    )
    assert [r[0] for r in journal] == [
        "ORGANIZATION_CREATED",
        "ROLE_GRANTED",
        "DOCUMENT_CREATED",
        "PAGE_CREATED",
        "PAGE_ARCHIVED",
        "PAGE_CREATED",
    ]
    provisioned = await _rows(
        pg, MAIN_ORG,
        "SELECT actor_system FROM app.audit_log WHERE operation = 'USER_PROVISIONED'"
        " AND object_id = $1",
        result.user_id,
    )  # fmt: skip
    assert [r[0] for r in provisioned] == ["system:canary"]


async def test_run_again_it_adds_nothing(archive_env: ArchiveEnv):
    pg = archive_env.pg
    service = canary_service(archive_env)
    first = await service.run(REQUEST)
    count_sql = (
        "SELECT (SELECT count(*) FROM app.organization), (SELECT count(*) FROM app.app_user),"
        " (SELECT count(*) FROM app.document), (SELECT count(*) FROM app.page),"
        " (SELECT count(*) FROM app.audit_log)"
    )
    before = await _rows(pg, first.organization_id, count_sql)

    again = await service.run(REQUEST)

    assert (again.organization_id, again.user_id, again.document_id) == (
        first.organization_id,
        first.user_id,
        first.document_id,
    )
    assert not again.organization_created
    assert not again.document_created
    assert again.archived_page_id is None
    assert again.draft_page_id is None
    assert await _rows(pg, first.organization_id, count_sql) == before


async def test_no_canary_string_reaches_the_journal(archive_env: ArchiveEnv):
    result = await canary_service(archive_env).run(REQUEST)
    for org in (result.organization_id, MAIN_ORG):
        rows = await _rows(archive_env.pg, org, "SELECT row_to_json(a)::text FROM app.audit_log a")
        assert rows
        assert all(CANARY_WORD not in r[0] for r in rows)


async def test_refused_without_a_main_organisation(archive_env: ArchiveEnv):
    conn = await owner_connection(archive_env.pg)
    try:
        await conn.execute("UPDATE app.organization SET is_main = false WHERE id = $1", MAIN_ORG)
    finally:
        await conn.close()
    with pytest.raises(MainOrganizationMissingError):
        await canary_service(archive_env).run(REQUEST)
