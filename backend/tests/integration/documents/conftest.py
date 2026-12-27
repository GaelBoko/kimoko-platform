"""Fixtures of the `documents` integration tests: the real private application and members."""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from typing import cast
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import create_engine
from kimoko.core.pagination import CursorCodec
from kimoko.main_api import build_app
from kimoko.modules.storage.api import LocalKeyProvider, ObjectStore
from tests.fixtures.keycloak import InMemoryIdentityProvider
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.test_me_api import (
    ORG_B,
    ORG_C,
    _add_organization,
    _grant,
    _StubVerifier,
    _user_id,
)


@pytest.fixture
async def client(
    kimoko_postgres_at_head: KimokoPostgres,
    main_org: UUID,
    identity_provider: InMemoryIdentityProvider,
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
        engine,
        verifier=_StubVerifier(),
        cursors=CursorCodec([secrets.token_bytes(32)]),
        identity_provider=identity_provider,
        # Download links (E4.4) only sign with the organisation key: the store is never read.
        object_store=cast(ObjectStore, object()),
        key_provider=LocalKeyProvider(secrets.token_bytes(48)),
        portal_url="https://portail.test",  # public link of a publication (E12.1c1)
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
    """In B: Ben and Ada authors, Cleo archivist, Dan org_admin, Eve plain member; in C: Fay."""
    pg = kimoko_postgres_at_head
    names = ("sub-ben", "sub-ada", "sub-cleo", "sub-dan", "sub-eve", "sub-fay")
    users = {s: await _user_id(sessions, s) for s in names}
    await _grant(pg, ORG_B, users["sub-ben"], "author")
    await _grant(pg, ORG_B, users["sub-ada"], "author")
    await _grant(pg, ORG_B, users["sub-cleo"], "archivist")
    await _grant(pg, ORG_B, users["sub-dan"], "org_admin")
    await _grant(pg, ORG_B, users["sub-eve"], "visitor")
    await _grant(pg, ORG_C, users["sub-fay"], "author")
    return users
