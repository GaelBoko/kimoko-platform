"""`GET /admin/fixity-reports` (E13.2b; INV-4, INV-5, INV-9, ADR 0092).

Real private application, role `app_rw`. Archivist and administrator read the integrity checks of
their organisation (filters, cursor, 30-day coverage per copy); an author gets `403`; another
organisation sees nothing. The answer holds identifiers, copy, date and outcome only (canary).
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from datetime import timedelta
from uuid import UUID

import asyncpg
import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock, ids
from kimoko.core.db import create_engine
from kimoko.core.pagination import CursorCodec
from kimoko.main_api import PREFIX, build_app
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.admin import test_audit_verify_api as base
from tests.integration.identity.test_me_api import (
    ORG_B,
    ORG_C,
    _add_organization,
    _grant,
    _headers,
    _StubVerifier,
    _user_id,
)

pytestmark = pytest.mark.docker

people = base.people
URL = f"{PREFIX}/admin/fixity-reports"
CANARY = "CANARY-FIXITY-5519"


@pytest.fixture
async def client(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
) -> AsyncIterator[httpx.AsyncClient]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=2,
    )
    await _add_organization(pg, ORG_B, "org-b", "{}")
    await _add_organization(pg, ORG_C, "org-c", "{}")
    app = build_app(
        engine, verifier=_StubVerifier(), cursors=CursorCodec([secrets.token_bytes(32)])
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            yield http
    finally:
        await engine.dispose()


async def _checks(pg: KimokoPostgres, org: UUID, rows: list[tuple[str, str, int]]) -> list[UUID]:
    """One archive file, then `(copy, outcome, age in days)` checks of it; returns check ids."""
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            return await _insert_checks(conn, org, rows)
    finally:
        await conn.close()


async def _insert_checks(
    conn: asyncpg.Connection, org: UUID, rows: list[tuple[str, str, int]]
) -> list[UUID]:
    await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(org))
    file_id = ids.new_id()
    await conn.execute(
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role,"
        " media_type, size_bytes, sha256, encryption) VALUES ($1, $2, 'archive', $3,"
        " 'archival_rendition', 'application/pdf', 3, repeat('d', 64), 'page_dek')",
        file_id,
        org,
        f"{org}/{CANARY}/{file_id}",
    )
    created = []
    for copy, outcome, age in rows:
        check_id = ids.new_id()
        await conn.execute(
            "INSERT INTO app.fixity_check (id, organization_id, file_object_id,"
            " copy_location, checked_at, outcome, observed_sha256)"
            " VALUES ($1, $2, $3, $4, $5, $6, NULL)",
            check_id,
            org,
            file_id,
            copy,
            clock.now() - timedelta(days=age),
            outcome,
        )
        created.append(check_id)
    return created


async def _archivist(
    pg: KimokoPostgres, sessions: async_sessionmaker[AsyncSession], org: UUID
) -> None:
    await _grant(pg, org, await _user_id(sessions, "sub-ari"), "archivist")


async def test_archivist_and_administrator_read_the_report_without_content(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
):
    pg = kimoko_postgres_at_head
    await _archivist(pg, sessions, ORG_B)
    await _checks(pg, ORG_B, [("primary", "ok", 1), ("replica", "mismatch", 2)])

    for who in ("sub-ada+mfa", "sub-ari+mfa"):
        response = await client.get(URL, headers=_headers(who, ORG_B))
        assert response.status_code == 200, who
        body = response.json()
        assert [i["outcome"] for i in body["items"]] == ["ok", "mismatch"]
        assert set(body["items"][0]) == {
            "id",
            "file_object_id",
            "copy_location",
            "checked_at",
            "outcome",
        }
        assert body["coverage"]["archive_files"] == 1
        copies = {c["copy_location"]: c for c in body["coverage"]["copies"]}
        assert (copies["primary"]["checked_files"], copies["primary"]["failed_files"]) == (1, 0)
        assert (copies["replica"]["checked_files"], copies["replica"]["failed_files"]) == (1, 1)
        assert CANARY not in response.text  # INV-9: nothing of the object key or content


async def test_an_author_is_refused(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    response = await client.get(URL, headers=_headers("sub-ben", ORG_B))
    assert response.status_code == 403


async def test_filters_and_cursor(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    await _checks(
        kimoko_postgres_at_head,
        ORG_B,
        [("primary", "ok", 1), ("primary", "missing", 2), ("primary", "ok", 40)],
    )
    headers = _headers("sub-ada+mfa", ORG_B)

    failed = (await client.get(URL, headers=headers, params={"outcome": "missing"})).json()
    assert [i["outcome"] for i in failed["items"]] == ["missing"]

    since = (clock.now() - timedelta(days=10)).isoformat()
    recent = (await client.get(URL, headers=headers, params={"from": since})).json()
    assert len(recent["items"]) == 2

    first = (await client.get(URL, headers=headers, params={"limit": 2})).json()
    assert len(first["items"]) == 2
    assert first["next_cursor"]
    second = (
        await client.get(URL, headers=headers, params={"limit": 2, "cursor": first["next_cursor"]})
    ).json()
    assert len(second["items"]) == 1
    assert second["next_cursor"] is None
    assert {i["id"] for i in first["items"]}.isdisjoint(i["id"] for i in second["items"])
    # A cursor is bound to its filters.
    other = await client.get(
        URL, headers=headers, params={"outcome": "ok", "cursor": first["next_cursor"]}
    )
    assert other.status_code == 400


async def test_another_organisation_sees_nothing(
    client: httpx.AsyncClient, people: dict[str, UUID], kimoko_postgres_at_head: KimokoPostgres
):
    await _checks(kimoko_postgres_at_head, ORG_B, [("primary", "ok", 1)])
    response = await client.get(URL, headers=_headers("sub-cy+mfa", ORG_C))
    body = response.json()
    assert response.status_code == 200
    assert body["items"] == []
    assert body["coverage"]["archive_files"] == 0
    # An administrator of C cannot address the organisation B.
    assert (await client.get(URL, headers=_headers("sub-cy+mfa", ORG_B))).status_code == 404
