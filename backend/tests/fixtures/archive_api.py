"""The private application with the archiving endpoint, a real MinIO and members (E5.4c).

The renderer and the validator are doubles (the real ones are tested in `test_rendition.py`);
database, rights, encryption, object store, seal and outbox are real. Import `archive_env` and
`people` into the test module.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import create_engine, session_factory
from kimoko.core.ids import new_id
from kimoko.core.pagination import CursorCodec
from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.action_tokens import ActionTokens
from kimoko.main_api import PREFIX, build_app
from kimoko.modules.archiving.api import PageArchiveService, PageSealer
from kimoko.modules.storage.api import (
    Bucket,
    FileDownloads,
    LocalKeyProvider,
    OrganizationKeys,
    S3ObjectStore,
)
from tests.fixtures.identity import owner_connection
from tests.fixtures.keycloak import InMemoryIdentityProvider
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.archiving.test_archive_preview_api import KEY, Renderer, Validator
from tests.integration.documents.conftest import people
from tests.integration.documents.test_blocks_api import _text
from tests.integration.documents.test_pages_api import _add, _document
from tests.integration.identity.test_me_api import (
    ORG_B,
    ORG_C,
    _add_organization,
    _headers,
    _StubVerifier,
)

__all__ = ["ArchiveEnv", "archive_env", "client", "people"]

TITLE_CANARY = "canari-e54c-titre-prive"


@dataclass
class ArchiveEnv:
    client: httpx.AsyncClient
    pg: KimokoPostgres
    tokens: ActionTokens
    store: S3ObjectStore
    provider: LocalKeyProvider
    sessions: async_sessionmaker[AsyncSession]
    policies: PolicyRegistry
    renderer: Renderer
    validator: Validator

    async def complete_page(self, document_id: str | None = None, **more: Any) -> tuple[str, str]:
        """(document id, page id) of a draft of Ben that passes the seven checks."""
        document = document_id or await _document(self.client)
        body = {
            "title": TITLE_CANARY,
            "author_label": "Ben",
            "unsourced_accepted": True,
            "blocks": [_text("Un texte.")],
        } | more
        created = await _add(self.client, document, **body)
        assert created.status_code == 201, created.text
        return document, str(created.json()["id"])

    async def preview(self, page_id: str, subject: str = "sub-ben", org: UUID = ORG_B) -> Any:
        response = await self.client.post(
            f"{PREFIX}/pages/{page_id}/archive:preview", headers=_headers(subject, org)
        )
        assert response.status_code == 200, response.text
        return response.json()

    async def archive(
        self,
        page_id: str,
        token: str | None,
        *,
        subject: str = "sub-ben",
        org: UUID = ORG_B,
        key: str | None = None,
        body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        headers = _headers(subject, org)
        headers["Idempotency-Key"] = key or str(new_id())
        return await self.client.post(
            f"{PREFIX}/pages/{page_id}/archive",
            json=body if body is not None else {"archive_token": token, "confirm": True},
            headers=headers,
        )

    async def seal_document(
        self,
        document_id: str,
        *,
        subject: str = "sub-ben",
        org: UUID = ORG_B,
        confirmation: str | None = None,
        key: str | None = None,
    ) -> httpx.Response:
        """`POST /documents/{id}/seal`, typing « SCELLER » and the slug unless told otherwise."""
        if confirmation is None:
            shown = await self.client.get(
                f"{PREFIX}/documents/{document_id}", headers=_headers(subject, org)
            )
            confirmation = f"SCELLER {shown.json()['slug']}"
        return await self.client.post(
            f"{PREFIX}/documents/{document_id}/seal",
            json={"confirmation": confirmation},
            headers=_headers(subject, org) | {"Idempotency-Key": key or str(new_id())},
        )

    async def add_page(self, document_id: str, **more: Any) -> httpx.Response:
        return await _add(self.client, document_id, **more)

    async def seal_one(self, document_id: str | None = None, **more: Any) -> tuple[str, str]:
        """A page previewed and archived by Ben: (document id, page id)."""
        document, page = await self.complete_page(document_id, **more)
        token = (await self.preview(page))["archive_token"]
        done = await self.archive(page, token)
        assert done.status_code == 200, done.text
        return document, page

    async def rows(self, sql: str, *args: object) -> list[Any]:
        conn = await owner_connection(self.pg)
        try:
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_org_id', $1, true)", str(ORG_B))
                return list(await conn.fetch(sql, *args))
        finally:
            await conn.close()


@pytest.fixture
async def archive_env(
    kimoko_postgres_at_head: KimokoPostgres,
    kimoko_minio: KimokoMinio,
    main_org: UUID,
    identity_provider: InMemoryIdentityProvider,
) -> AsyncIterator[ArchiveEnv]:
    pg = kimoko_postgres_at_head
    store = S3ObjectStore(
        endpoint=kimoko_minio.endpoint,
        presign_endpoint=kimoko_minio.endpoint,
        buckets={Bucket(kind): name for kind, name in kimoko_minio.buckets.items()},
        access_key=kimoko_minio.access_key,
        secret_key=kimoko_minio.secret_key,
    )
    engine = create_engine(
        pg.dsn("app_rw", "kimoko_private"),
        SecretStr(pg.passwords["app_rw"]),
        application_name="kimoko-test",
        pool_size=3,
    )
    await _add_organization(pg, ORG_B, "org-b", "{}")
    await _add_organization(pg, ORG_C, "org-c", "{}")
    provider = LocalKeyProvider(secrets.token_bytes(48))
    keys = OrganizationKeys(provider)
    tokens = ActionTokens([KEY])
    renderer, validator = Renderer(), Validator()
    service = PageArchiveService(
        session_factory(engine),
        store=store,
        keys=keys,
        downloads=FileDownloads(store, keys),
        renderer=renderer,  # type: ignore[arg-type]
        validator=validator,  # type: ignore[arg-type]
        tokens=tokens,
        sealer=PageSealer(
            store=store, provider=provider, software_version="0.1.0", renderer="weasyprint-63"
        ),
        max_page_bytes=10_000_000,
        timeout_seconds=5,
    )
    app = build_app(
        engine,
        verifier=_StubVerifier(),
        cursors=CursorCodec([secrets.token_bytes(32)]),
        identity_provider=identity_provider,
        object_store=store,
        key_provider=provider,
        page_archive=service,
        action_tokens=tokens,
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            yield ArchiveEnv(
                http,
                pg,
                tokens,
                store,
                provider,
                session_factory(engine),
                app.state.policies,
                renderer,
                validator,
            )
    finally:
        await engine.dispose()


@pytest.fixture
def client(archive_env: ArchiveEnv) -> httpx.AsyncClient:
    """What the `people` fixture of the documents tests calls the application."""
    return archive_env.client
