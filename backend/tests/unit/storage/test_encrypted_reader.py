"""Reading an encrypted object at any position, in clear, without a disk (E13.4b)."""

from __future__ import annotations

import asyncio
import io
import secrets
from collections.abc import AsyncIterator
from typing import Any

import pytest

from kimoko.modules.storage.api import Bucket, EncryptedReader, EnvelopeError
from kimoko.modules.storage.domain.envelope import SEGMENT_BYTES, encrypt_stream
from kimoko.modules.storage.domain.keys import object_context

DEK = b"k" * 32
KEY = "org/export.zip"


class _Store:
    def __init__(self, data: bytes) -> None:
        self.data = data

    async def get_stream(
        self, bucket: Bucket, key: str, *, start: int = 0, end: int | None = None
    ) -> AsyncIterator[bytes]:
        yield self.data[start : None if end is None else end + 1]


async def _stored(clear: bytes) -> bytes:
    async def chunks() -> AsyncIterator[bytes]:
        yield clear

    context = object_context(Bucket.WORKING, KEY)
    return b"".join([c async for c in encrypt_stream(DEK, chunks(), context=context)])


def _reader(stored: bytes, size: int) -> io.BufferedReader:
    store: Any = _Store(stored)
    loop = asyncio.get_running_loop()
    return io.BufferedReader(EncryptedReader(store, DEK, Bucket.WORKING, KEY, size, loop))


@pytest.mark.parametrize("size", [1, SEGMENT_BYTES, 65 * SEGMENT_BYTES, 65 * SEGMENT_BYTES + 7])
async def test_any_position_reads_the_clear_bytes(size: int):
    clear = secrets.token_bytes(size)
    stored = await _stored(clear)

    def read() -> None:
        reader = _reader_in_thread
        reader.seek(-min(size, 30), io.SEEK_END)
        assert reader.read() == clear[-30:]
        reader.seek(size // 2)
        assert reader.read(200_000) == clear[size // 2 : size // 2 + 200_000]
        reader.seek(0)
        assert reader.read() == clear

    _reader_in_thread = _reader(stored, size)
    await asyncio.to_thread(read)


async def test_an_altered_or_shortened_object_is_refused():
    clear = secrets.token_bytes(2 * SEGMENT_BYTES)
    stored = await _stored(clear)
    altered = stored[:-1] + bytes([stored[-1] ^ 1])
    with pytest.raises(EnvelopeError):
        await asyncio.to_thread(_reader(altered, len(clear)).read)
    short = stored[: 16 + SEGMENT_BYTES + 16]
    with pytest.raises(EnvelopeError):  # one whole segment less, announced as the whole object
        await asyncio.to_thread(_reader(short, SEGMENT_BYTES).read)
