"""Fixtures shared by the ingestion integration tests (MinIO, PostgreSQL)."""

from __future__ import annotations

import os
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.modules.storage.api import Bucket, LocalKeyProvider, OrganizationKeys, S3ObjectStore
from tests.fixtures.minio import KimokoMinio
from tests.fixtures.postgres import KimokoPostgres
from tests.integration.identity.test_me_api import ORG_B, _add_organization, _user_id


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
async def ben(
    kimoko_postgres_at_head: KimokoPostgres,
    sessions: async_sessionmaker[AsyncSession],
    main_org: UUID,
) -> UUID:
    await _add_organization(kimoko_postgres_at_head, ORG_B, "org-b", "{}")
    return await _user_id(sessions, "sub-ben")


@pytest.fixture
def keys() -> OrganizationKeys:
    return OrganizationKeys(LocalKeyProvider(os.urandom(48)))
