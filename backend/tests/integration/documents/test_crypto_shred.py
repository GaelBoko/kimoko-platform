"""The cryptographic erasure of a withdrawn page (E12.4c; H-02, DB-15, INV-1, INV-6; ADR 0091).

The page is archived then withdrawn by the owner through `withdraw_page`, as the services would
leave it (both approvals, `executed_at`, `crypto_shred`), with a key. `PageKeyShredding` erases
the key; `DerivedErasure` then deletes the recognised text and the derivatives (decision A).
People (`people`): in B, Ben author, Cleo archivist, Dan administrator; Dan and Cleo approve, with
the second factor.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import asyncpg
import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.audit import AuditActor
from kimoko.core.db import DbScope, UnitOfWork
from kimoko.core.ids import new_id
from kimoko.modules.ingestion.services.erasure import DerivedErasure
from kimoko.modules.storage.api import Bucket, PageKeyShredding
from tests.fixtures.identity import owner_connection
from tests.fixtures.postgres import KimokoPostgres
from tests.fixtures.withdrawals import withdraw_page
from tests.integration.documents.test_blocks_api import _call, _draft, _text
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _mark_archived
from tests.integration.identity.test_me_api import ORG_B

pytestmark = pytest.mark.docker

ADMIN = "sub-dan+mfa"
ACTOR = AuditActor.system_actor("system:crypto-shred")
CANARY = f"canarieffacement {new_id().hex[-16:]}"


class _Deletions:
    """An object store that only records the deletions (no MinIO needed here)."""

    def __init__(self) -> None:
        self.deleted: list[tuple[Bucket, str]] = []

    async def delete(self, bucket: Bucket, key: str) -> None:
        self.deleted.append((bucket, key))


async def _withdrawn_page(
    client: httpx.AsyncClient,
    pg: KimokoPostgres,
    people: dict[str, UUID],
    *,
    crypto_shred: bool = True,
) -> tuple[str, dict[str, Any], UUID, UUID]:
    """(document id, page body, withdrawal id, derivative file id) of a withdrawn page that has a
    key, a recognised text and a thumbnail."""
    document_id, page, _ = await _draft(client, _text(CANARY))
    page_id = UUID(page["id"])
    block_id = UUID(page["blocks"][0]["id"])
    await _mark_archived(pg, document_id, page["id"], people["sub-ben"])
    derivative = new_id()
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, encryption, scan_state) VALUES ($1, $2, 'derivatives', $3,"
        " 'thumbnail', 'image/webp', 3, repeat('c', 64), 'org_dek', 'clean')",
        derivative,
        ORG_B,
        f"{ORG_B}/{page_id}/thumbnail/{'c' * 64}.webp",
    )
    for sql, args in (
        (
            "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
            " VALUES ($1, $2, 'local/keys/x:v1', '\\x01')",
            (page_id, ORG_B),
        ),
        (
            "INSERT INTO app.page_text (id, organization_id, page_id, block_id, engine,"
            " engine_version, plain_text) VALUES ($1, $2, $3, $4, 'native', '1', $5)",
            (new_id(), ORG_B, page_id, block_id, CANARY),
        ),
        (
            "INSERT INTO app.block_derivative (id, organization_id, page_id, block_id, kind,"
            " file_id, source_sha256, engine, engine_version)"
            " VALUES ($1, $2, $3, $4, 'thumbnail', $5, repeat('d', 64), 'pillow', '1')",
            (new_id(), ORG_B, page_id, block_id, derivative),
        ),
    ):
        await _owner_sql(pg, ORG_B, sql, *args)
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            withdrawal = await withdraw_page(
                conn,
                page_id,
                reason_code="personal_data",
                reason_text="Une personne demande l'effacement.",
                public_notice="Page retirée.",
                requested_by=people["sub-ben"],
                approved_by_admin=people["sub-dan"],
                approved_by_archivist=people["sub-cleo"],
                crypto_shred=crypto_shred,
            )
    finally:
        await conn.close()
    return document_id, page, withdrawal, derivative


async def _shred(
    sessions: async_sessionmaker[AsyncSession],
    people: dict[str, UUID],
    document_id: str,
    page_id: UUID,
    withdrawal: UUID,
) -> bool:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await PageKeyShredding().shred(
            uow,
            ACTOR,
            ORG_B,
            page_id=page_id,
            document_id=UUID(document_id),
            withdrawal_id=withdrawal,
            shredded_by=people["sub-cleo"],
        )


async def _owner_fetch(pg: KimokoPostgres, sql: str, *args: object) -> list[asyncpg.Record]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            return list(await conn.fetch(sql, *args))
    finally:
        await conn.close()


async def _journal(pg: KimokoPostgres, operation: str) -> list[str]:
    rows = await _owner_fetch(
        pg, "SELECT details::text AS d FROM app.audit_log WHERE operation = $1 ORDER BY seq",
        operation,
    )  # fmt: skip
    return [r["d"] for r in rows]


async def test_the_key_of_a_page_withdrawn_for_erasure_is_erased_once(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    pg = kimoko_postgres_at_head
    document_id, page, withdrawal, _ = await _withdrawn_page(client, pg, people)
    page_id = UUID(page["id"])

    assert await _shred(sessions, people, document_id, page_id, withdrawal) is True
    assert await _shred(sessions, people, document_id, page_id, withdrawal) is False  # rejeu

    (key,) = await _owner_fetch(
        pg, "SELECT wrapped_dek, shredded_by FROM app.page_key WHERE page_id = $1", page_id
    )
    assert (key["wrapped_dek"], key["shredded_by"]) == (None, people["sub-cleo"])
    journal = await _journal(pg, "PAGE_CRYPTO_SHREDDED")
    assert [json.loads(d) for d in journal] == [
        {"withdrawal_id": str(withdrawal), "document_id": document_id}
    ]
    events = await _owner_fetch(
        pg,
        "SELECT payload::text AS p FROM app.outbox_event WHERE event_type = 'PageCryptoShredded'",
    )
    assert len(events) == 1
    assert CANARY not in "".join(journal) + events[0]["p"]  # identifiers only (INV-6)
    # INV-1: the page, its number and its seal are what they were.
    (row,) = await _owner_fetch(
        pg, "SELECT state, number, sealed_hash FROM app.page WHERE id = $1", page_id
    )
    assert (row["state"], row["number"], row["sealed_hash"]) == ("withdrawn", 1, "b" * 64)


async def test_a_withdrawal_without_erasure_keeps_its_key(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    pg = kimoko_postgres_at_head
    document_id, page, withdrawal, _ = await _withdrawn_page(client, pg, people, crypto_shred=False)
    # The trigger's message (`page_key_shred_refused`) is not mapped: the unit of work hides it.
    with pytest.raises(Exception, match="INTERNAL_ERROR"):
        await _shred(sessions, people, document_id, UUID(page["id"]), withdrawal)
    (key,) = await _owner_fetch(
        pg, "SELECT wrapped_dek FROM app.page_key WHERE page_id = $1", UUID(page["id"])
    )
    assert key["wrapped_dek"] == b"\x01"


async def test_decision_a_the_derived_data_go_with_the_key(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    pg = kimoko_postgres_at_head
    document_id, page, withdrawal, derivative = await _withdrawn_page(client, pg, people)
    page_id = UUID(page["id"])
    store = _Deletions()

    async def erase() -> None:
        async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
            await DerivedErasure(store).erase(  # type: ignore[arg-type]  # a recording fake
                uow, ACTOR, ORG_B, page_id=page_id, withdrawal_id=withdrawal
            )

    # The key still there: the database refuses (`trg_a_block_immutable` on the text of the block,
    # which goes first; `trg_page_text_erasure` behind it), and the text of the block stays.
    with pytest.raises(Exception, match="PAGE_SEALED"):  # mapped from `page_sealed`
        await erase()
    assert store.deleted == []
    kept = await _owner_fetch(pg, "SELECT text_plain FROM app.block WHERE page_id = $1", page_id)
    assert len(kept) == 1
    assert CANARY in kept[0]["text_plain"]
    for table in ("page_text", "block_derivative"):  # their own guard, the owner included
        with pytest.raises(asyncpg.PostgresError, match="derived_erasure_refused"):
            await _owner_fetch(pg, f"DELETE FROM app.{table} WHERE page_id = $1", page_id)  # noqa: S608

    await _shred(sessions, people, document_id, page_id, withdrawal)
    await erase()
    for sql in (
        "SELECT 1 FROM app.page_text WHERE page_id = $1",
        "SELECT 1 FROM app.block_derivative WHERE page_id = $1",
    ):
        assert await _owner_fetch(pg, sql, page_id) == [], sql
    assert store.deleted == [(Bucket.DERIVATIVES, f"{ORG_B}/{page_id}/thumbnail/{'c' * 64}.webp")]
    (record,) = await _owner_fetch(pg, "SELECT 1 FROM app.file_object WHERE id = $1", derivative)
    assert record is not None  # the record of a file stays (E3.1)
    journal = await _journal(pg, "PAGE_DERIVATIVES_ERASED")
    assert [json.loads(d) for d in journal] == [
        {"withdrawal_id": str(withdrawal), "blocks": 1, "texts": 1, "derivatives": 1, "files": 1}
    ]
    assert CANARY not in "".join(journal)  # numbers only (INV-6)
    # Option 2 (ADR 0091): the text typed into the block is emptied too, the seal is not.
    ((content, plain, caption),) = await _owner_fetch(
        pg, "SELECT text_content::text, text_plain, caption FROM app.block WHERE page_id = $1",
        page_id,
    )  # fmt: skip
    assert (content, plain, caption) == ('{"type": "doc", "content": []}', None, None)
    blocks = await _owner_fetch(
        pg, "SELECT row_to_json(b)::text AS r FROM app.block b WHERE page_id = $1", page_id
    )
    assert CANARY not in "".join(r["r"] for r in blocks)  # canary
    (row,) = await _owner_fetch(
        pg, "SELECT number, sealed_hash FROM app.page WHERE id = $1", page_id
    )
    assert (row["number"], row["sealed_hash"]) == (1, "b" * 64)
    archive = await _owner_fetch(
        pg, "SELECT 1 FROM app.file_object f JOIN app.page p ON p.archival_file_id = f.id"
        " WHERE p.id = $1", page_id,
    )  # fmt: skip
    assert len(archive) == 1  # the archived rendition is never deleted (INV-1)


async def test_after_the_erasure_nobody_reads_the_page_any_more(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    """The approvers read the quarantine until the key is erased; then the page shows its notice
    only, to them too (`content_erased`). Canary: its text is shown to nobody."""
    pg = kimoko_postgres_at_head
    document_id, page, withdrawal, _ = await _withdrawn_page(client, pg, people)
    page_id = UUID(page["id"])

    before = await _call(client, "GET", f"/pages/{page_id}", subject=ADMIN)
    assert before.status_code == 200, before.text
    assert before.json()["withdrawal"]["quarantine_read"] is True

    await _shred(sessions, people, document_id, page_id, withdrawal)
    for subject in (ADMIN, "sub-cleo+mfa", "sub-ben"):
        after = await _call(client, "GET", f"/pages/{page_id}", subject=subject)
        assert after.status_code == 200, after.text
        notice = after.json()["withdrawal"]
        assert (notice["quarantine_read"], notice["content_erased"]) == (False, True), subject
        assert CANARY not in after.text, subject
