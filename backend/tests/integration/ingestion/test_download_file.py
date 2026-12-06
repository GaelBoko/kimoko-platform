"""Reading a private file back through the real application (E3.5; SEC-10, INV-4/5, INV-11).

An upload goes all the way: announce, parts, complete (API), verification and scan (worker steps
called directly), then `GET /uploads/{id}/download-url` and `GET /files/content/{token}`: the
decrypted bytes come back with the serving headers, the access to the original is journaled, and
no link works before `clean`, after 60 s, for another organisation's file or when forged.
Canary: the content of Ben's file appears nowhere but in his own downloads.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import AsyncIterable, AsyncIterator
from datetime import timedelta
from uuid import UUID

import asyncpg
import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core import clock
from kimoko.core.db import DbScope, UnitOfWork, create_engine
from kimoko.core.ids import new_id
from kimoko.core.pagination import CursorCodec
from kimoko.main_api import PREFIX, build_app
from kimoko.modules.ingestion.domain.antivirus import ScanResult
from kimoko.modules.ingestion.services.scan import UploadScanner
from kimoko.modules.ingestion.services.verification import UploadVerifier
from kimoko.modules.storage.api import (
    Bucket,
    LocalKeyProvider,
    OrganizationKeys,
    S3ObjectStore,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.keycloak import InMemoryIdentityProvider
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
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

CANARY = b"canari-e35-contenu-prive"


def _new_body() -> bytes:
    """Content-addressed keys: a body shared between tests would reuse an object encrypted with
    another test's key."""
    return b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + secrets.token_bytes(5000) + CANARY


class CleanScanner:
    async def scan(self, chunks: AsyncIterable[bytes]) -> ScanResult:
        _ = [c async for c in chunks]
        return ScanResult(infected=False)


@pytest.fixture
def provider() -> LocalKeyProvider:
    return LocalKeyProvider(secrets.token_bytes(48))


@pytest.fixture
async def store(kimoko_minio: KimokoMinio) -> S3ObjectStore:
    return S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )


@pytest.fixture
async def client(
    kimoko_postgres_at_head: KimokoPostgres,
    main_org: UUID,
    identity_provider: InMemoryIdentityProvider,
    store: S3ObjectStore,
    provider: LocalKeyProvider,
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
    owner = await owner_connection(pg)  # a fresh provider cannot unwrap an earlier test's key
    try:
        await owner.execute("TRUNCATE app.organization_key")
    finally:
        await owner.close()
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
            yield http
    finally:
        await engine.dispose()


@pytest.fixture
async def people(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    client: httpx.AsyncClient,
) -> dict[str, UUID]:
    pg = kimoko_postgres_at_head
    users = {s: await _user_id(sessions, s) for s in ("sub-ada", "sub-ben", "sub-cleo")}
    await _grant(pg, ORG_B, users["sub-ada"], "author")
    await _grant(pg, ORG_B, users["sub-ben"], "author")
    await _grant(pg, ORG_C, users["sub-cleo"], "author")
    return users


async def _upload(client: httpx.AsyncClient, body_bytes: bytes) -> str:
    """Announce and send the (single, last) part, complete: what the browser does."""
    headers = _headers("sub-ben", ORG_B)
    body = {
        "filename": "été notes.png",
        "media_type": "image/png",
        "size_bytes": len(body_bytes),
        "sha256": hashlib.sha256(body_bytes).hexdigest(),
        "purpose": "block_file",
    }
    plan = (
        await client.post(
            f"{PREFIX}/uploads", json=body, headers=headers | {"Idempotency-Key": str(new_id())}
        )
    ).json()
    async with httpx.AsyncClient() as browser:
        assert (await browser.put(plan["parts"][0]["url"], content=body_bytes)).status_code == 200
    done = await client.post(f"{PREFIX}/uploads/{plan['upload_id']}/complete", headers=headers)
    assert done.status_code == 202
    return str(plan["upload_id"])


async def _settle(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    provider: LocalKeyProvider,
    upload_id: str,
    *,
    scan: bool = True,
) -> None:
    keys = OrganizationKeys(provider)
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        await UploadVerifier(store, keys).verify(uow, ORG_B, UUID(upload_id))
    if scan:
        async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
            await UploadScanner(store, keys, CleanScanner()).scan(uow, ORG_B, UUID(upload_id))


async def _link(
    client: httpx.AsyncClient, upload_id: str, subject: str = "sub-ben"
) -> httpx.Response:
    org = ORG_B if subject != "sub-cleo" else ORG_C
    return await client.get(
        f"{PREFIX}/uploads/{upload_id}/download-url", headers=_headers(subject, org)
    )


async def test_a_clean_file_is_read_back_decrypted_with_the_serving_headers(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    provider: LocalKeyProvider,
    people: dict[str, UUID],
    kimoko_postgres_at_head: KimokoPostgres,
):
    body = _new_body()
    upload_id = await _upload(client, body)
    await _settle(sessions, store, provider, upload_id)

    link = await _link(client, upload_id)
    assert link.status_code == 200
    url = link.json()["url"]
    assert url.startswith(f"{PREFIX}/files/content/")

    # The link alone is the capability: no Authorization header.
    response = await client.get(url)
    assert response.status_code == 200
    assert response.content == body
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "sandbox"
    assert response.headers["content-disposition"].startswith("inline; filename*=UTF-8''")
    assert "%C3%A9t%C3%A9" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "private, no-store"

    # FILE_ACCESSED, once per link issued, without content or file name (INV-6).
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_owner", "kimoko_private"))
    try:
        await conn.execute("SELECT set_config('app.current_org_id', $1, false)", str(ORG_B))
        rows = await conn.fetch(
            "SELECT details::text AS d, actor_id FROM app.audit_log"
            " WHERE operation = 'FILE_ACCESSED'"
        )
    finally:
        await conn.close()
    assert len(rows) == 1
    assert rows[0]["actor_id"] == people["sub-ben"]
    assert "notes" not in rows[0]["d"]
    assert CANARY.decode() not in rows[0]["d"]


async def test_no_link_before_the_scan_says_clean(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    provider: LocalKeyProvider,
    people: dict[str, UUID],
):
    body = _new_body()
    upload_id = await _upload(client, body)
    assert (await _link(client, upload_id)).status_code == 404  # not even verified
    await _settle(sessions, store, provider, upload_id, scan=False)
    assert (await _link(client, upload_id)).status_code == 404  # verified, not scanned


async def test_only_the_creator_gets_a_link_and_a_forged_one_is_refused(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    provider: LocalKeyProvider,
    people: dict[str, UUID],
):
    body = _new_body()
    upload_id = await _upload(client, body)
    await _settle(sessions, store, provider, upload_id)
    for subject in ("sub-ada", "sub-cleo"):
        refused = await _link(client, upload_id, subject)
        assert refused.status_code == 404
        assert CANARY.decode() not in refused.text

    url = (await _link(client, upload_id)).json()["url"]
    payload, _, signature = url.rpartition("/")[2].partition(".")
    for bad in (f"{payload}.{'A' * len(signature)}", f"{payload[:-2]}xx.{signature}", "x.y", "abc"):
        assert (await client.get(f"{PREFIX}/files/content/{bad}")).status_code == 404


async def test_a_link_expires_after_sixty_seconds(
    client: httpx.AsyncClient,
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    provider: LocalKeyProvider,
    people: dict[str, UUID],
    monkeypatch: pytest.MonkeyPatch,
):
    body = _new_body()
    upload_id = await _upload(client, body)
    await _settle(sessions, store, provider, upload_id)
    url = (await _link(client, upload_id)).json()["url"]
    assert (await client.get(url)).status_code == 200

    real_now = clock.now
    monkeypatch.setattr(clock, "now", lambda: real_now() + timedelta(seconds=61))
    assert (await client.get(url)).status_code == 404
