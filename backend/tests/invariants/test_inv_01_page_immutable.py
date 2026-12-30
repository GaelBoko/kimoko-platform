"""INV-1 — an archived page, its blocks and its citations never change (CLAUDE.md §3).

Structural guarantee by direct SQL (E5.5): triggers refuse the change to `app_rw` and to the table
owner alike. The only way out of `archived` is `withdrawn` (H-02). The twin tests through the API
are at the end of this file: a page archived through the real endpoint (E5.4c).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import pytest

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.main_api import PREFIX
from kimoko.modules.publication.publisher import handlers
from kimoko.modules.publication.publisher.page_removal import remove_page_from_publications
from kimoko.modules.storage.api import Bucket, S3ObjectStore
from tests.fixtures.archive_api import ArchiveEnv
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.withdrawals import withdraw_page
from tests.integration.documents.test_blocks_api import _call, _text
from tests.integration.documents.test_pages_api import _delete, _page, _patch
from tests.integration.identity.test_me_api import ORG_B, _headers
from tests.integration.publication.test_future_pages import published
from tests.integration.publication.test_publication_requests_service import (  # noqa: F401
    World,
    world,
)
from tests.integration.publication.test_publisher_service import Zone, zone  # noqa: F401
from tests.invariants._archived import ORG_A, SEALED_A, USER_A, connection, fails

pytestmark = pytest.mark.docker


@pytest.fixture(params=["app_rw", "owner"])
async def conn(
    request: pytest.FixtureRequest, kimoko_postgres_at_head: KimokoPostgres
) -> AsyncIterator[asyncpg.Connection]:
    async for opened in connection(kimoko_postgres_at_head, request.param):
        yield opened


async def test_an_archived_page_cannot_be_modified_replaced_or_deleted(conn: asyncpg.Connection):
    for sql in (
        "UPDATE app.page SET title = 'autre' WHERE id = $1",
        "UPDATE app.page SET sealed_hash = repeat('f', 64) WHERE id = $1",
        "UPDATE app.page SET number = 2 WHERE id = $1",
        "UPDATE app.page SET state = 'draft', number = NULL, draft_position = 1 WHERE id = $1",
        "DELETE FROM app.page WHERE id = $1",
    ):
        await fails(conn, "page_sealed", sql, SEALED_A)


async def test_the_only_way_out_of_archived_is_withdrawn_and_it_is_final(conn: asyncpg.Connection):
    await fails(
        conn,
        "page_sealed",
        "UPDATE app.page SET state = 'withdrawn', title = 'autre' WHERE id = $1",
        SEALED_A,
    )  # nothing else changes with the state (H-02)
    await withdraw_page(conn, SEALED_A)
    await fails(
        conn, "page_sealed", "UPDATE app.page SET state = 'archived' WHERE id = $1", SEALED_A
    )
    await fails(conn, "page_sealed", "DELETE FROM app.page WHERE id = $1", SEALED_A)


async def test_a_page_is_withdrawn_only_with_a_request_approved_twice(conn: asyncpg.Connection):
    """H-02, ADR 0089: `trg_page_withdrawn_approved`, a second guarantee besides the service."""
    withdraw = "UPDATE app.page SET state = 'withdrawn' WHERE id = $1"
    insert = (
        "INSERT INTO app.page_withdrawal (id, organization_id, page_id, reason_code, reason_text,"
        " public_notice, requested_by, approved_by_admin, approved_by_admin_at,"
        " approved_by_archivist, approved_by_archivist_at, cancelled_at)"
        " VALUES ($1, $2, $3, 'legal_obligation', 'Motif fictif', 'Page retirée', $4, $4, now(),"
        " $5::uuid, CASE WHEN $5::uuid IS NULL THEN NULL ELSE now() END, $6)"
    )
    # The fixture leaves one open request on the sealed page: cancel it (`uq_page_withdrawal_open`).
    await conn.execute(
        "UPDATE app.page_withdrawal SET cancelled_at = $2"
        " WHERE page_id = $1 AND executed_at IS NULL AND cancelled_at IS NULL",
        SEALED_A,
        clock.now(),
    )
    other = await conn.fetchval(
        "SELECT id FROM app.app_user WHERE id <> $1 ORDER BY id LIMIT 1", USER_A
    )
    await fails(conn, "withdrawal_not_approved", withdraw, SEALED_A)  # no request
    cancelled = await conn.fetchval("SELECT now()")
    await conn.execute(insert, new_id(), ORG_A, SEALED_A, USER_A, other, cancelled)
    await fails(conn, "withdrawal_not_approved", withdraw, SEALED_A)  # approved twice, cancelled
    request = new_id()
    await conn.execute(insert, request, ORG_A, SEALED_A, USER_A, None, None)
    await fails(conn, "withdrawal_not_approved", withdraw, SEALED_A)  # one approval only
    await conn.execute(
        "UPDATE app.page_withdrawal SET approved_by_archivist = $2,"
        " approved_by_archivist_at = now() WHERE id = $1",
        request, other,
    )  # fmt: skip
    await conn.execute(withdraw, SEALED_A)  # both approvals: the service then sets `executed_at`
    assert (
        await conn.fetchval("SELECT state::text FROM app.page WHERE id = $1", SEALED_A)
        == "withdrawn"
    )


async def test_only_the_legal_erasure_empties_the_text_of_a_block_and_never_the_seal(
    conn: asyncpg.Connection,
):
    """Option 2 of ADR 0091 (Gael, 28/12/2026), the one exception to INV-1: once a withdrawn
    page's key is erased, the text typed into its blocks may be emptied; nothing else moves."""
    erase = (
        "UPDATE app.block SET text_plain = NULL, caption = NULL,"
        ' text_content = \'{"type": "doc", "content": []}\'::jsonb WHERE page_id = $1'
    )
    shred = (
        "UPDATE app.page_key SET wrapped_dek = NULL, shredded_at = now(), shredded_by = $2"
        " WHERE page_id = $1"
    )
    await conn.execute(
        "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
        " VALUES ($1, $2, 'local/keys/x:v1', '\\x01') ON CONFLICT DO NOTHING",
        SEALED_A, ORG_A,
    )  # fmt: skip
    seal = await conn.fetchrow("SELECT * FROM app.page_seal WHERE page_id = $1", SEALED_A)
    await fails(conn, "page_sealed", erase, SEALED_A)  # archived
    await withdraw_page(conn, SEALED_A, crypto_shred=True)
    await fails(conn, "page_sealed", erase, SEALED_A)  # withdrawn, key not erased yet
    await conn.execute(shred, SEALED_A, USER_A)
    await fails(
        conn, "page_sealed", "UPDATE app.block SET language = 'en' WHERE page_id = $1", SEALED_A
    )
    await fails(conn, "page_sealed", "DELETE FROM app.block WHERE page_id = $1", SEALED_A)
    await conn.execute(erase, SEALED_A)
    assert await conn.fetchrow("SELECT * FROM app.page_seal WHERE page_id = $1", SEALED_A) == seal
    row = await conn.fetchrow("SELECT number, sealed_hash FROM app.page WHERE id = $1", SEALED_A)
    assert (row["number"], row["sealed_hash"]) == (1, "e" * 64)


async def test_through_the_api_an_archived_page_and_its_blocks_no_longer_change(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    env = archive_env
    _, page = await env.seal_one()
    read = await _page(env.client, page)
    etag, block = read.headers["ETag"], read.json()["blocks"][0]["id"]
    refused = [
        await _patch(env.client, page, etag, title="autre"),
        await _delete(env.client, page, etag),
        await _call(env.client, "POST", f"/pages/{page}/blocks", etag, body=_text("après")),
        await _call(env.client, "PATCH", f"/blocks/{block}", etag, body={"caption": "après"}),
        await _call(env.client, "DELETE", f"/blocks/{block}", etag),
    ]
    assert [(r.status_code, r.json()["code"]) for r in refused] == [(409, "PAGE_SEALED")] * 5
    # Archiving it again is refused as well, and nothing moved.
    again = await env.archive(page, "x")
    assert (again.status_code, again.json()["code"]) == (409, "PAGE_SEALED")
    (row,) = await env.rows(
        "SELECT title, number, state::text FROM app.page WHERE id = $1", UUID(page)
    )
    assert (row["number"], row["state"]) == (1, "archived")
    assert row["title"] != "autre"


async def test_withdrawing_a_publication_leaves_its_archived_pages_as_they_were(
    world: World,  # noqa: F811
):
    """E12.1a (H-23): the end of a publication deletes its public copy, never the archive."""
    page, _ = await world.page(_text("une page publiée"))
    pub = await published(world)
    columns = "title, number, state::text, sealed_hash, archived_at, archival_file_id"
    before = await world.sql(f"SELECT {columns} FROM app.page WHERE id = $1", page)  # noqa: S608
    blocks_sql = "SELECT row_to_json(b)::text FROM app.block b WHERE page_id = $1"
    blocks = await world.sql(blocks_sql, page)

    done = await world.client.post(
        f"{PREFIX}/publications/{pub.publication_id}/withdraw",
        json={"reason": "Retrait demandé, contenu à revoir."},
        headers=_headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())},
    )

    assert done.status_code == 202, done.text
    assert await world.sql(f"SELECT {columns} FROM app.page WHERE id = $1", page) == before  # noqa: S608
    assert await world.sql(blocks_sql, page) == blocks
    with pytest.raises(asyncpg.PostgresError, match="page_sealed"):
        await world.sql("UPDATE app.page SET title = 'autre' WHERE id = $1", page)


async def test_suspending_and_resuming_a_publication_leaves_its_archived_pages_as_they_were(
    world: World,  # noqa: F811
):
    """E12.1b (H-12, DOM-11): moderation moves the publication, never the archive."""
    page, _ = await world.page(_text("une page publiée"))
    pub = await published(world)
    columns = "title, number, state::text, sealed_hash, archived_at, archival_file_id"
    before = await world.sql(f"SELECT {columns} FROM app.page WHERE id = $1", page)  # noqa: S608
    blocks_sql = "SELECT row_to_json(b)::text FROM app.block b WHERE page_id = $1"
    blocks = await world.sql(blocks_sql, page)
    admin = _headers("sub-dan+mfa", ORG_B)

    for action, body in (
        ("suspend", {"reason": "Signalement reçu, à vérifier."}),
        ("resume", None),
    ):
        done = await world.client.post(
            f"{PREFIX}/publications/{pub.publication_id}/{action}",
            json=body,
            headers=admin | {"Idempotency-Key": str(new_id())},
        )
        assert done.status_code == 202, done.text
        assert await world.sql(f"SELECT {columns} FROM app.page WHERE id = $1", page) == before  # noqa: S608
        assert await world.sql(blocks_sql, page) == blocks


async def test_a_withdrawal_approved_twice_only_moves_the_page_to_withdrawn(
    archive_env: ArchiveEnv, people: dict[str, UUID]
):
    """E12.4b (H-02): the second approval executes the request; the state is the only column of
    the page that changes, the number stays reserved (INV-2), the blocks are untouched."""
    env = archive_env
    _, page = await env.seal_one()
    columns = "title, number, sealed_hash, archived_at, archival_file_id"
    page_sql = f"SELECT {columns} FROM app.page WHERE id = $1"  # noqa: S608
    blocks_sql = "SELECT row_to_json(b)::text FROM app.block b WHERE page_id = $1 ORDER BY id"
    before = (await env.rows(page_sql, UUID(page)), await env.rows(blocks_sql, UUID(page)))

    asked = await env.client.post(
        f"{PREFIX}/pages/{page}/withdrawal-requests",
        json={
            "reason_code": "personal_data",
            "reason_text": "Une personne demande l'effacement de ses données.",
            "public_notice": "Page retirée à la demande d'une personne citée.",
        },
        headers=_headers("sub-ben", ORG_B) | {"Idempotency-Key": str(new_id())},
    )
    assert asked.status_code == 201, asked.text
    for subject in ("sub-dan+mfa", "sub-cleo+mfa"):
        approved = await env.client.post(
            f"{PREFIX}/withdrawal-requests/{asked.json()['id']}/approve",
            headers=_headers(subject, ORG_B) | {"Idempotency-Key": str(new_id())},
        )
        assert approved.status_code == 200, approved.text
    assert approved.json()["state"] == "executed"

    after = (await env.rows(page_sql, UUID(page)), await env.rows(blocks_sql, UUID(page)))
    assert after == before
    (state,) = await env.rows("SELECT state::text AS s FROM app.page WHERE id = $1", UUID(page))
    assert state["s"] == "withdrawn"


async def test_a_revoked_consent_takes_the_page_out_of_its_publication_never_out_of_the_archive(
    world: World,  # noqa: F811
    zone: Zone,  # noqa: F811
):
    """E12.3 (H-11): the page leaves the publication; the archived page and its blocks stay."""
    page, _ = await world.page(_text("une page publiée"))
    await published(world)
    columns = "title, number, state::text, sealed_hash, archived_at, archival_file_id"
    before = await world.sql(f"SELECT {columns} FROM app.page WHERE id = $1", page)  # noqa: S608
    blocks_sql = "SELECT row_to_json(b)::text FROM app.block b WHERE page_id = $1"
    blocks = await world.sql(blocks_sql, page)

    async with UnitOfWork(world.sessions, DbScope.for_organization(ORG_B)) as uow:
        removed = await remove_page_from_publications(
            uow,
            zone.zone,
            handlers.CONSENT_REVOCATION_ACTOR,
            organization_id=ORG_B,
            page_id=page,
            cause="consent_revoked",
            details={},
        )

    assert len(removed) == 1
    assert await world.sql(f"SELECT {columns} FROM app.page WHERE id = $1", page) == before  # noqa: S608
    assert await world.sql(blocks_sql, page) == blocks
    with pytest.raises(asyncpg.PostgresError, match="page_sealed"):
        await world.sql("UPDATE app.page SET title = 'autre' WHERE id = $1", page)


async def test_the_key_of_an_archived_page_is_never_erased(conn: asyncpg.Connection):
    """H-02, ADR 0091: the cryptographic erasure is for a page withdrawn for it, never for an
    archived page, by `app_rw` or by the owner (`trg_page_key_shred_allowed`)."""
    await conn.execute(
        "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
        " SELECT $1, organization_id, 'local/keys/x:v1', '\\x01' FROM app.page WHERE id = $1"
        " ON CONFLICT DO NOTHING",
        SEALED_A,
    )
    await fails(
        conn,
        "page_key_shred_refused",
        "UPDATE app.page_key SET wrapped_dek = NULL, shredded_at = now(),"
        " shredded_by = (SELECT archived_by FROM app.page WHERE id = $1) WHERE page_id = $1",
        SEALED_A,
    )


async def test_an_object_of_the_archive_is_never_deleted_even_after_an_erasure() -> None:
    """Pas de suppression physique dans `archive` (CLAUDE.md §3): the erasure destroys the key,
    the store refuses to delete an archived object before reaching the network."""
    store = S3ObjectStore.__new__(S3ObjectStore)  # no client needed: refused before any call
    with pytest.raises(PermissionError, match="INV-1"):
        await store.delete(Bucket.ARCHIVE, "org/doc/page/archival_rendition/x.pdf")
