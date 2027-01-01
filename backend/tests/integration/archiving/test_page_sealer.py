"""`PageSealer` on the real database and a real MinIO (E5.4b; INV-1, INV-2, INV-6, R5, ADR 0028,
0031, 0033).

No endpoint yet (E5.4c): the draft is made through the API, the sealer is called in a transaction
as the archiving service will. Canary: the text of the draft and the title must not reach the
journal, the object keys or the sealed objects in clear.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import UnitOfWork, create_engine
from kimoko.core.errors import KimokoError
from kimoko.core.ids import new_id
from kimoko.core.pagination import CursorCodec
from kimoko.core.security.access import AccessPolicy
from kimoko.core.tenancy import TenantContext
from kimoko.main_api import build_app
from kimoko.modules.archiving.api import PageSealer
from kimoko.modules.documents.api import read_draft_snapshot
from kimoko.modules.identity.api import SECOND_FACTOR
from kimoko.modules.storage.api import (
    Bucket,
    FileRole,
    FileService,
    LocalKeyProvider,
    OrganizationKeys,
    S3ObjectStore,
    content_key,
    decrypt_stream,
    encrypt_stream,
    encrypted_size,
    object_context,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.keycloak import InMemoryIdentityProvider
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_consents_api import _record
from tests.integration.documents.test_documents_api import _owner_sql
from tests.integration.documents.test_pages_api import _add, _document
from tests.integration.documents.test_sources_api import _cite, _source
from tests.integration.identity.test_me_api import (
    ORG_B,
    ORG_C,
    _add_organization,
    _StubVerifier,
)

pytestmark = pytest.mark.docker

CANARY = "canari-e54b-texte-prive"


@dataclass
class Env:
    client: httpx.AsyncClient
    store: S3ObjectStore
    provider: LocalKeyProvider
    policies: Any


@pytest.fixture
def store(kimoko_minio: KimokoMinio) -> S3ObjectStore:
    return S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )


@pytest.fixture
async def env(
    kimoko_postgres_at_head: KimokoPostgres,
    main_org: UUID,
    identity_provider: InMemoryIdentityProvider,
    store: S3ObjectStore,
) -> AsyncIterator[Env]:
    pg = kimoko_postgres_at_head
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=3,
    )
    await _add_organization(pg, ORG_B, "org-b", "{}")
    await _add_organization(pg, ORG_C, "org-c", "{}")
    provider = LocalKeyProvider(secrets.token_bytes(48))
    app = build_app(
        engine,
        verifier=_StubVerifier(),
        cursors=CursorCodec([secrets.token_bytes(32)]),
        identity_provider=identity_provider,
        object_store=store,
        key_provider=provider,
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            yield Env(http, store, provider, app.state.policies)
    finally:
        await engine.dispose()


@pytest.fixture
def client(env: Env) -> httpx.AsyncClient:
    return env.client


def _policy(env: Env, user: UUID) -> AccessPolicy:
    context = TenantContext.for_member(ORG_B, user, ["author"], mfa=True)
    return AccessPolicy(context, env.policies, SECOND_FACTOR)


async def _working_file(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    user: UUID,
    content: bytes,
    *,
    media_type: str,
    role: FileRole,
    extension: str,
    purpose: str = "block_file",
) -> UUID:
    """A clean file as ingestion leaves it: encrypted under the organisation key in `working`."""
    sha256 = hashlib.sha256(content).hexdigest()
    key = content_key(ORG_B, role=role, sha256=sha256, extension=extension)
    scope = TenantContext.for_member(ORG_B, user, ["author"], mfa=True).db_scope()
    async with UnitOfWork(sessions, scope) as uow:
        org_key = await OrganizationKeys(env.provider).dek(uow, ORG_B)
    await env.store.put_stream(
        Bucket.WORKING,
        key,
        encrypt_stream(org_key, _one(content), context=object_context(Bucket.WORKING, key)),
    )
    file_id = new_id()
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.file_object (id, organization_id, bucket, object_key, role, media_type,"
        " size_bytes, sha256, encryption, scan_state, created_by) VALUES ($1, $2, 'working', $3,"
        " $4::text::app.file_role, $5, $6, $7, 'org_dek', 'clean', $8)",
        file_id,
        ORG_B,
        key,
        role.value,
        media_type,
        encrypted_size(len(content)),
        sha256,
        user,
    )
    await _owner_sql(
        pg,
        ORG_B,
        "INSERT INTO app.upload (id, organization_id, purpose, filename, announced_media_type,"
        " announced_size, announced_sha256, s3_upload_id, working_key, part_size, file_id,"
        " scan_state, completed_at, expires_at, created_by) VALUES ($1, $2, $3, 'f', $4, 1, $5,"
        " 's3', $6, 5242880, $7, 'clean', now(), now(), $8)",
        new_id(),
        ORG_B,
        purpose,
        media_type,
        sha256,
        f"{ORG_B}/uploads/{file_id}",
        file_id,
        user,
    )
    return file_id


async def _one(value: bytes) -> AsyncIterator[bytes]:
    yield value


@dataclass
class Draft:
    page_id: UUID
    document_id: UUID
    preview_id: UUID
    image: bytes  # fresh per test: the store outlives the tests, the keys do not
    pdf: bytes


async def _draft(
    env: Env,
    sessions: async_sessionmaker[AsyncSession],
    pg: KimokoPostgres,
    user: UUID,
    *,
    twice: bool = False,
) -> Draft:
    image_bytes = b"PNG-image-" + secrets.token_bytes(3000)
    pdf_bytes = b"%PDF-1.7 apercu " + secrets.token_bytes(500)
    image = await _working_file(
        env, sessions, pg, user, image_bytes, media_type="image/png", role=FileRole.BLOCK_FILE,
        extension="png",
    )  # fmt: skip
    blocks: list[dict[str, Any]] = [
        _text(CANARY),
        {"type": "image", "file_id": str(image), "caption": "Le marché", "language": "ln"},
    ]
    if twice:
        blocks.append({"type": "image", "file_id": str(image)})
    document_id = await _document(env.client)
    created = await _add(env.client, document_id, title=CANARY, author_label="Ben", blocks=blocks)
    assert created.status_code == 201, created.text
    page = created.json()
    cited = await _cite(
        env.client, page["blocks"][0]["id"], created.headers["ETag"],
        source=_source("Ouvrage, 1998"), locator="p. 4",
    )  # fmt: skip
    assert cited.status_code == 201, cited.text
    consent = await _record(env.client, block_id=page["blocks"][1]["id"])
    assert consent.status_code == 201, consent.text
    preview = await _working_file(
        env, sessions, pg, user, pdf_bytes, media_type="application/pdf",
        role=FileRole.ARCHIVAL_RENDITION, extension="pdf",
    )  # fmt: skip
    return Draft(UUID(page["id"]), UUID(document_id), preview, image_bytes, pdf_bytes)


def _sealer(env: Env) -> PageSealer:
    return PageSealer(
        store=env.store, provider=env.provider, software_version="0.1.0", renderer="weasyprint-63"
    )


async def _seal(
    env: Env, sessions: async_sessionmaker[AsyncSession], user: UUID, draft: Draft,
    *, fail_after: bool = False,
) -> Any:  # fmt: skip
    policy = _policy(env, user)
    async with UnitOfWork(sessions, policy.context.db_scope()) as uow:
        snapshot = await read_draft_snapshot(uow, policy, draft.page_id)
        preview = await FileService(env.store).get(uow, ORG_B, draft.preview_id)
        sealed = await _sealer(env).seal(uow, _actor(policy), snapshot, preview, sealed_by=user)
        if fail_after:
            raise RuntimeError("rolled back")
    return sealed


def _actor(policy: AccessPolicy) -> Any:
    from kimoko.core.audit import AuditActor

    return AuditActor.of(policy.context)


async def _rows(pg: KimokoPostgres, sql: str, *args: object) -> list[Any]:
    conn = await owner_connection(pg)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            return list(await conn.fetch(sql, *args))
    finally:
        await conn.close()


async def _open_archived(env: Env, page_id: UUID, key: str, pg: KimokoPostgres) -> bytes:
    """The clear content of an archive object, read with the key of the page only."""
    (row,) = await _rows(
        pg, "SELECT kek_ref, wrapped_dek FROM app.page_key WHERE page_id = $1", page_id
    )
    dek = await env.provider.unwrap(ORG_B, bytes(row["wrapped_dek"]), row["kek_ref"])
    chunks = decrypt_stream(
        dek, env.store.get_stream(Bucket.ARCHIVE, key), context=object_context(Bucket.ARCHIVE, key)
    )
    return b"".join([c async for c in chunks])


async def test_a_draft_is_sealed_encrypted_under_the_key_of_its_page(
    env: Env,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
):
    pg, ben = kimoko_postgres_at_head, people["sub-ben"]
    draft = await _draft(env, sessions, pg, ben)
    sealed = await _seal(env, sessions, ben, draft)

    assert sealed.number == 1
    (page,) = await _rows(
        pg,
        "SELECT state::text, number, draft_position, sealed_hash, archival_file_id, archived_by"
        " FROM app.page WHERE id = $1",
        draft.page_id,
    )
    assert (page["state"], page["number"], page["draft_position"]) == ("archived", 1, None)
    assert page["sealed_hash"] == sealed.sealed_hash
    assert page["archived_by"] == ben
    (document,) = await _rows(
        pg,
        "SELECT state::text, next_page_number FROM app.document WHERE id = $1",
        draft.document_id,
    )
    assert (document["state"], document["next_page_number"]) == ("archived", 2)

    # The manifest object: its digest is the sealed hash, its content what §6.6 describes.
    (seal,) = await _rows(
        pg,
        "SELECT s.manifest_sha256, s.audit_entry_id, f.object_key, f.bucket::text, f.encryption"
        " FROM app.page_seal s JOIN app.file_object f ON f.id = s.manifest_file_id"
        " WHERE s.page_id = $1",
        draft.page_id,
    )
    assert (seal["bucket"], seal["encryption"]) == ("archive", "page_dek")
    manifest_bytes = await _open_archived(env, draft.page_id, seal["object_key"], pg)
    assert hashlib.sha256(manifest_bytes).hexdigest() == seal["manifest_sha256"]
    assert seal["manifest_sha256"] == sealed.sealed_hash
    manifest = json.loads(manifest_bytes)
    assert manifest["page"]["number"] == 1
    assert manifest["document"]["slug"]
    assert manifest["organization"]["slug"] == "org-b"
    assert [b["type"] for b in manifest["blocks"]] == ["text", "image"]
    assert manifest["blocks"][0]["sources"][0]["locator"] == "p. 4"
    assert manifest["blocks"][1]["file"]["sha256"] == hashlib.sha256(draft.image).hexdigest()
    assert manifest["blocks"][1]["file"]["size"] == len(draft.image)
    assert manifest["archival_rendition"]["sha256"] == hashlib.sha256(draft.pdf).hexdigest()
    assert manifest["consents"][0]["block_position"] == 2
    assert manifest["sealed_by"]["display_name"]
    assert manifest["software"] == {
        "name": "kimoko",
        "version": "0.1.0",
        "renderer": "weasyprint-63",
    }
    assert "Kimoko" not in manifest_bytes.decode()

    # Files: archived copies, encrypted under the page key, the block points at its copy.
    (block,) = await _rows(
        pg,
        "SELECT f.object_key, f.bucket::text, f.encryption, f.scan_state::text"
        " FROM app.block b JOIN app.file_object f ON f.id = b.file_id"
        " WHERE b.page_id = $1 AND b.type = 'image'",
        draft.page_id,
    )
    assert (block["bucket"], block["encryption"], block["scan_state"]) == (
        "archive", "page_dek", "clean",
    )  # fmt: skip
    assert await _open_archived(env, draft.page_id, block["object_key"], pg) == draft.image
    (rendition,) = await _rows(
        pg,
        "SELECT f.object_key, f.role::text FROM app.page p JOIN app.file_object f"
        " ON f.id = p.archival_file_id WHERE p.id = $1",
        draft.page_id,
    )
    assert rendition["role"] == "archival_rendition"
    assert await _open_archived(env, draft.page_id, rendition["object_key"], pg) == draft.pdf
    # The organisation key does not open what the page key protects.
    scope = _policy(env, people["sub-ben"]).context.db_scope()
    async with UnitOfWork(sessions, scope) as uow:
        org_key = await OrganizationKeys(env.provider).dek(uow, ORG_B)
    with pytest.raises(Exception):  # noqa: B017, PT011 - an authentication failure of the envelope
        _ = b"".join(
            [
                c
                async for c in decrypt_stream(
                    org_key,
                    env.store.get_stream(Bucket.ARCHIVE, block["object_key"]),
                    context=object_context(Bucket.ARCHIVE, block["object_key"]),
                )
            ]
        )

    # Journal (INV-6): one PAGE_ARCHIVED entry, the seal names it, and no content in it.
    entries = await _rows(
        pg,
        "SELECT id, operation, details::text FROM app.audit_log WHERE operation = 'PAGE_ARCHIVED'",
    )
    assert len(entries) == 1
    assert entries[0]["id"] == seal["audit_entry_id"]
    assert CANARY not in entries[0]["details"]
    keys = await _rows(pg, "SELECT object_key FROM app.file_object")
    assert not any(CANARY in k["object_key"] for k in keys)

    # INV-1: nothing of the archived page can be written any more, even by the owner.
    with pytest.raises(Exception, match="page_sealed"):
        await _owner_sql(pg, ORG_B, "UPDATE app.page SET title = 'x' WHERE id = $1", draft.page_id)


async def test_a_file_used_by_two_blocks_is_copied_once(
    env: Env,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
):
    pg = kimoko_postgres_at_head
    draft = await _draft(env, sessions, pg, people["sub-ben"], twice=True)
    await _seal(env, sessions, people["sub-ben"], draft)
    files = await _rows(
        pg,
        "SELECT DISTINCT b.file_id FROM app.block b WHERE b.page_id = $1 AND b.type = 'image'",
        draft.page_id,
    )
    assert len(files) == 1


async def test_a_rolled_back_attempt_leaves_orphans_that_the_next_one_replaces(
    env: Env,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
):
    """ADR 0031: the objects of an abandoned attempt were written with a key nobody kept."""
    pg, ben = kimoko_postgres_at_head, people["sub-ben"]
    draft = await _draft(env, sessions, pg, ben)
    with pytest.raises(RuntimeError):
        await _seal(env, sessions, ben, draft, fail_after=True)
    assert await _rows(pg, "SELECT 1 FROM app.page_key") == []
    (page,) = await _rows(pg, "SELECT state::text FROM app.page WHERE id = $1", draft.page_id)
    assert page["state"] == "draft"  # nothing committed
    assert await _rows(pg, "SELECT 1 FROM app.audit_log WHERE operation = 'PAGE_ARCHIVED'") == []

    await _seal(env, sessions, ben, draft)  # the orphans are replaced, not reused
    (row,) = await _rows(
        pg,
        "SELECT f.object_key FROM app.block b JOIN app.file_object f ON f.id = b.file_id"
        " WHERE b.page_id = $1 AND b.type = 'image'",
        draft.page_id,
    )
    assert await _open_archived(env, draft.page_id, row["object_key"], pg) == draft.image


async def test_a_file_that_differs_from_its_record_is_refused_and_nothing_is_sealed(
    env: Env,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
):
    pg, ben = kimoko_postgres_at_head, people["sub-ben"]
    draft = await _draft(env, sessions, pg, ben)
    await _owner_sql(
        pg,
        ORG_B,
        "UPDATE app.file_object SET sha256 = repeat('0', 64) WHERE role = 'archival_rendition'",
    )
    with pytest.raises(KimokoError):
        await _seal(env, sessions, ben, draft)
    (page,) = await _rows(pg, "SELECT state::text FROM app.page WHERE id = $1", draft.page_id)
    assert page["state"] == "draft"
    assert await _rows(pg, "SELECT 1 FROM app.page_seal") == []
