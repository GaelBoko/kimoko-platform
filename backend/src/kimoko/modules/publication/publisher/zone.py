"""The public zone as the publisher holds it: `publisher_writer` and the bucket writer account.

Opened once by `worker-publisher` from `PublisherSettings`, the only configuration carrying these
credentials (ARCHITECTURE.md §3.3, DEPLOYMENT.md §8). `check` runs at start-up: a worker that
cannot write to the public zone stops instead of taking publication jobs it would fail.
`settings` also gives the publisher its private store and key service (to read and decrypt the
archived files, E11.3b): `JobResources.settings` is typed for the other workers only.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from kimoko.core import db
from kimoko.core.config import PublisherSettings
from kimoko.modules.publication.publisher.bucket import PublicBucket
from kimoko.modules.publication.publisher.cache import CachePurger, cache_purger

__all__ = ["PublicZone", "open_public_zone"]

APPLICATION_NAME = "kimoko-publisher"
# A write must land in the public base as `publisher_writer`, never under another role.
_WHO: str = "SELECT current_user, current_database()"
_EXPECTED = ("publisher_writer", "kimoko_public")


@dataclass(frozen=True)
class PublicZone:
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    bucket: PublicBucket
    purger: CachePurger
    settings: PublisherSettings | None = None  # None in tests of the public writes alone

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncSession]:
        """One transaction of `kimoko_public` (DATABASE_DESIGN.md §16: one per publication)."""
        async with self.sessions.begin() as session:
            yield session

    async def check(self) -> None:
        async with self.sessions() as session:
            who = tuple((await session.execute(text(_WHO))).one())
        if who != _EXPECTED:
            raise RuntimeError("the public zone must be opened as publisher_writer")
        await self.bucket.check()

    async def close(self) -> None:
        await self.engine.dispose()


def open_public_zone(settings: PublisherSettings, *, pool_size: int = 5) -> PublicZone:
    engine = db.create_engine(
        settings.public_database_writer_url,
        settings.public_database_writer_password_file,
        application_name=APPLICATION_NAME,
        pool_size=pool_size,
    )
    bucket = PublicBucket(
        endpoint=str(settings.s3_endpoint).rstrip("/"),
        bucket=settings.kimoko_storage_bucket_public,
        access_key=settings.s3_public_writer_access_key_file.get_secret_value().strip(),
        secret_key=settings.s3_public_writer_secret_key_file.get_secret_value().strip(),
    )
    purge_url = settings.public_cache_purge_url
    return PublicZone(
        engine=engine,
        sessions=db.session_factory(engine),
        bucket=bucket,
        purger=cache_purger(str(purge_url) if purge_url is not None else None),
        settings=settings,
    )
