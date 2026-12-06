"""Antivirus step on real MinIO and PostgreSQL, with a fake scanner (E3.4; INV-11).

The upload is verified first (E3.3c), then scanned: clean → `clean`; EICAR → `infected` and the
object is deleted; a scanner that fails leaves the file `scanning` (never a success).
"""

from __future__ import annotations

from collections.abc import AsyncIterable
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kimoko.core.db import DbScope, UnitOfWork
from kimoko.modules.ingestion.domain.antivirus import ScannerError, ScanResult
from kimoko.modules.ingestion.services.scan import UploadScanner
from kimoko.modules.storage.api import (
    Bucket,
    FileService,
    OrganizationKeys,
    S3ObjectStore,
    ScanState,
)
from tests.integration.ingestion.test_verify_upload import (
    ORG_B,
    PNG,
    _finished_upload,
    _state,
    _verify,
)

pytestmark = pytest.mark.docker

EICAR = rb"X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


class FakeScanner:
    """Finds EICAR in the stream; `broken` simulates clamd being down."""

    def __init__(self, *, broken: bool = False) -> None:
        self.broken = broken
        self.seen = b""

    async def scan(self, chunks: AsyncIterable[bytes]) -> ScanResult:
        if self.broken:
            raise ScannerError("down")
        self.seen = b"".join([c async for c in chunks])
        if EICAR in self.seen:
            return ScanResult(infected=True, signature="Eicar-Test-Signature")
        return ScanResult(infected=False)


async def _scan(
    sessions: async_sessionmaker[AsyncSession],
    store: S3ObjectStore,
    keys: OrganizationKeys,
    scanner: FakeScanner,
    upload_id: UUID,
) -> ScanState:
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await UploadScanner(store, keys, scanner).scan(uow, ORG_B, upload_id)


async def _file(sessions: async_sessionmaker[AsyncSession], store: S3ObjectStore, upload_id: UUID):
    record = await _state(sessions, upload_id)
    assert record.file_id is not None
    async with UnitOfWork(sessions, DbScope.for_organization(ORG_B)) as uow:
        return await FileService(store).get(uow, ORG_B, record.file_id)


async def test_a_clean_file_becomes_clean(sessions, store, keys, ben):  # type: ignore[no-untyped-def]
    upload_id = await _finished_upload(sessions, store, ben, PNG)
    await _verify(sessions, store, keys, upload_id)
    scanner = FakeScanner()

    assert await _scan(sessions, store, keys, scanner, upload_id) is ScanState.CLEAN
    assert scanner.seen == PNG  # the scanner saw the clear text, not the ciphertext
    assert (await _state(sessions, upload_id)).scan_state is ScanState.CLEAN
    assert (await _file(sessions, store, upload_id)).scan_state is ScanState.CLEAN
    # A second run settles nothing more.
    assert (
        await _scan(sessions, store, keys, FakeScanner(broken=True), upload_id) is ScanState.CLEAN
    )


async def test_eicar_is_infected_and_the_object_is_deleted(sessions, store, keys, ben):  # type: ignore[no-untyped-def]
    upload_id = await _finished_upload(sessions, store, ben, PNG + EICAR)
    await _verify(sessions, store, keys, upload_id)

    assert await _scan(sessions, store, keys, FakeScanner(), upload_id) is ScanState.INFECTED
    file = await _file(sessions, store, upload_id)
    assert file.scan_state is ScanState.INFECTED
    assert await store.head(Bucket.WORKING, file.object_key) is None


async def test_a_broken_scanner_is_not_a_success(sessions, store, keys, ben):  # type: ignore[no-untyped-def]
    upload_id = await _finished_upload(sessions, store, ben, PNG)
    await _verify(sessions, store, keys, upload_id)

    with pytest.raises(ScannerError):
        await _scan(sessions, store, keys, FakeScanner(broken=True), upload_id)
    assert (await _state(sessions, upload_id)).scan_state is ScanState.SCANNING
    assert (await _file(sessions, store, upload_id)).scan_state is ScanState.PENDING
