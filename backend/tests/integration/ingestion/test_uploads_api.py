"""`/uploads` through the real private application, MinIO and PostgreSQL (E3.3b; API-09, INV-4/5).

The browser's part is a plain `PUT` to the presigned URL; the server then trusts the store's list
of parts. Canary: the file name of Ben's upload must not appear in anything another member gets.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import AsyncIterator
from uuid import UUID

import asyncpg
import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import create_engine
from kimoko.core.ids import new_id
from kimoko.core.pagination import CursorCodec
from kimoko.main_api import PREFIX, build_app
from kimoko.modules.storage.api import Bucket, S3ObjectStore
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

CANARY = "canari-e33-fichier.png"
MIB = 1024 * 1024
BODY = secrets.token_bytes(5 * MIB) + secrets.token_bytes(5 * MIB) + secrets.token_bytes(2 * MIB)


@pytest.fixture
async def client(
    kimoko_postgres_at_head: KimokoPostgres,
    main_org: UUID,
    identity_provider: InMemoryIdentityProvider,
    kimoko_minio: KimokoMinio,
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
    store = S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )
    app = build_app(
        engine,
        verifier=_StubVerifier(),
        cursors=CursorCodec([secrets.token_bytes(32)]),
        identity_provider=identity_provider,
        object_store=store,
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


def _announce_body(**overrides: object) -> dict[str, object]:
    return {
        "filename": CANARY,
        "media_type": "image/png",
        "size_bytes": len(BODY),
        "sha256": hashlib.sha256(BODY).hexdigest(),
        "purpose": "block_file",
    } | overrides


async def _announce(
    client: httpx.AsyncClient, subject: str = "sub-ben", org: UUID = ORG_B, **overrides: object
) -> httpx.Response:
    headers = _headers(subject, org) | {"Idempotency-Key": str(new_id())}
    return await client.post(f"{PREFIX}/uploads", json=_announce_body(**overrides), headers=headers)


async def _send(plan: dict[str, object], numbers: set[int]) -> None:
    part_size = int(plan["part_size"])  # type: ignore[call-overload]
    async with httpx.AsyncClient() as browser:
        for part in plan["parts"]:  # type: ignore[attr-defined]
            number = part["number" if False else "part_number"]
            if number in numbers:
                chunk = BODY[(number - 1) * part_size : number * part_size]
                response = await browser.put(part["url"], content=chunk)
                assert response.status_code == 200


async def test_an_upload_goes_from_announce_to_complete(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    kimoko_minio: KimokoMinio,
    kimoko_postgres_at_head: KimokoPostgres,
):
    created = await _announce(client)
    assert created.status_code == 201
    plan = created.json()
    assert plan["part_size"] == 5 * MIB
    assert [p["part_number"] for p in plan["parts"]] == [1, 2, 3]
    await _send(plan, {1, 2, 3})

    headers = _headers("sub-ben", ORG_B)
    done = await client.post(f"{PREFIX}/uploads/{plan['upload_id']}/complete", headers=headers)
    assert done.status_code == 202
    assert done.headers["Location"].endswith(f"/uploads/{plan['upload_id']}")
    assert done.json() == {
        "upload_id": plan["upload_id"],
        "scan_state": "pending",
        "file_id": None,
        "media_type": "image/png",
    }
    # Assembled in `working` under the transit key, ready for the verification (E3.3c).
    key = f"{ORG_B}/uploads/{plan['upload_id']}"
    stored = kimoko_minio.client().head_object(Bucket=kimoko_minio.buckets["working"], Key=key)
    assert stored["ContentLength"] == len(BODY)
    # Completing again answers the same and emits the event once.
    again = await client.post(f"{PREFIX}/uploads/{plan['upload_id']}/complete", headers=headers)
    assert again.status_code == 202
    conn = await asyncpg.connect(kimoko_postgres_at_head.dsn("app_owner", "kimoko_private"))
    try:
        events = await conn.fetchval(
            "SELECT count(*) FROM app.outbox_event WHERE event_type = 'UploadCompleted'"
            " AND aggregate_id = $1",
            UUID(plan["upload_id"]),
        )
    finally:
        await conn.close()
    assert events == 1
    state = await client.get(f"{PREFIX}/uploads/{plan['upload_id']}", headers=headers)
    assert state.status_code == 200
    assert state.json()["scan_state"] == "pending"


async def test_an_interrupted_upload_resumes_with_fresh_urls(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    plan = (await _announce(client)).json()
    await _send(plan, {1})  # the connection drops after the first part
    headers = _headers("sub-ben", ORG_B)
    early = await client.post(f"{PREFIX}/uploads/{plan['upload_id']}/complete", headers=headers)
    assert early.status_code == 422
    assert early.json()["code"] == "UPLOAD_INCOMPLETE"

    refreshed = await client.post(
        f"{PREFIX}/uploads/{plan['upload_id']}/parts:refresh", headers=headers
    )
    assert refreshed.status_code == 200
    fresh = refreshed.json()
    assert [p["part_number"] for p in fresh["parts"]] == [2, 3]  # only what is left
    await _send(fresh | {"part_size": plan["part_size"]}, {2, 3})
    done = await client.post(f"{PREFIX}/uploads/{plan['upload_id']}/complete", headers=headers)
    assert done.status_code == 202


@pytest.mark.parametrize(
    ("overrides", "status", "code"),
    [
        ({"media_type": "image/svg+xml"}, 415, "UNSUPPORTED_MEDIA_TYPE"),
        ({"media_type": "image/heic"}, 415, "UNSUPPORTED_MEDIA_TYPE"),
        ({"size_bytes": 201 * MIB}, 422, "FILE_TOO_LARGE"),
        ({"purpose": "consent_proof", "media_type": "audio/wav"}, 415, "UNSUPPORTED_MEDIA_TYPE"),
    ],
)
async def test_a_forbidden_announce_is_refused_at_once(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    overrides: dict[str, object],
    status: int,
    code: str,
):
    response = await _announce(client, **overrides)
    assert response.status_code == status
    assert response.json()["code"] == code


async def test_rights_and_idempotency_are_enforced(
    client: httpx.AsyncClient, people: dict[str, UUID], main_org: UUID
):
    # A visitor of the main organisation holds no upload permission.
    forbidden = await _announce(client, "sub-alice", main_org)
    assert forbidden.status_code == 403
    missing = await client.post(
        f"{PREFIX}/uploads", json=_announce_body(), headers=_headers("sub-ben", ORG_B)
    )
    assert missing.status_code == 428
    key = {"Idempotency-Key": str(new_id())} | _headers("sub-ben", ORG_B)
    first = await client.post(f"{PREFIX}/uploads", json=_announce_body(), headers=key)
    replay = await client.post(f"{PREFIX}/uploads", json=_announce_body(), headers=key)
    assert replay.status_code == 201
    assert replay.json()["upload_id"] == first.json()["upload_id"]


async def test_an_upload_is_invisible_to_everyone_but_its_creator(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    plan = (await _announce(client)).json()
    url = f"{PREFIX}/uploads/{plan['upload_id']}"
    for token, org in (("sub-ada", ORG_B), ("sub-cleo", ORG_C), ("sub-ben", ORG_C)):
        for response in (
            await client.get(url, headers=_headers(token, org)),
            await client.post(f"{url}/complete", headers=_headers(token, org)),
            await client.post(f"{url}/parts:refresh", headers=_headers(token, org)),
        ):
            assert response.status_code in (403, 404)
            assert CANARY not in response.text
    owner = await client.get(url, headers=_headers("sub-ben", ORG_B))
    assert owner.status_code == 200


async def test_a_guest_uploads_a_block_file_only_with_an_actual_invitation(
    client: httpx.AsyncClient,
    people: dict[str, UUID],
    sessions: async_sessionmaker[AsyncSession],
    kimoko_postgres_at_head: KimokoPostgres,
):
    guest = await _user_id(sessions, "sub-gil")
    await _grant(kimoko_postgres_at_head, ORG_B, guest, "visitor")
    assert (await _announce(client, "sub-gil")).status_code == 403

    created = await client.post(
        f"{PREFIX}/documents", json={"title": "Fonds"}, headers=_headers("sub-ben", ORG_B)
    )
    conn = await owner_connection(kimoko_postgres_at_head)
    try:
        async with conn.transaction():
            await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
            await conn.execute(
                "INSERT INTO app.document_member (document_id, organization_id, user_id,"
                " role_code, invited_by) VALUES ($1, $2, $3, 'guest_contributor', $4)",
                UUID(created.json()["id"]),
                ORG_B,
                guest,
                people["sub-ben"],
            )
    finally:
        await conn.close()
    assert (await _announce(client, "sub-gil")).status_code == 201
    # The invitation opens block files only, not imports.
    imported = await _announce(client, "sub-gil", purpose="import", media_type="application/pdf")
    assert imported.status_code == 403
