"""Streaming AES-256-GCM container (E3.2; SEC-05, `docs/storage-format.md`).

Layout (all integers big-endian):

    header  = "KMKE" | version u8 = 1 | segment_size u32 | nonce_prefix 7 bytes      (16 bytes)
    segment = AES-256-GCM(plaintext of `segment_size` bytes, the last one 0..segment_size) | tag 16

The nonce of a segment is `nonce_prefix | counter u32 | last u8` (STREAM construction): reordering,
dropping, duplicating or truncating segments, or cutting the stream before the one flagged `last`,
fails authentication. The authenticated data of every segment is `header | context`; `context` binds
the container to where it lives (the object key), so a valid container copied under another key
does not decrypt. The SHA-256 of the file is always computed on the clear text, never here (§9.4).
Pure: no I/O besides iterating the chunks it is given.
"""

from __future__ import annotations

import os
import struct
from collections.abc import AsyncIterable, AsyncIterator
from typing import Final

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

__all__ = [
    "DEK_BYTES",
    "HEADER_BYTES",
    "SEGMENT_BYTES",
    "EnvelopeError",
    "decrypt_segments",
    "decrypt_stream",
    "encrypt_stream",
    "encrypted_size",
    "plaintext_size",
]

MAGIC: Final = b"KMKE"
VERSION: Final = 1
SEGMENT_BYTES: Final = 64 * 1024
TAG_BYTES: Final = 16
PREFIX_BYTES: Final = 7
HEADER_BYTES: Final = len(MAGIC) + 1 + 4 + PREFIX_BYTES
DEK_BYTES: Final = 32
_MAX_SEGMENT: Final = 16 * 1024 * 1024
_MAX_COUNTER: Final = 2**32 - 1


class EnvelopeError(Exception):
    """The container is malformed, truncated, altered, or the key or context is wrong."""


def encrypted_size(plaintext_size: int, segment_size: int = SEGMENT_BYTES) -> int:
    """Size of the container for a clear text of `plaintext_size` bytes."""
    segments = max(1, -(-plaintext_size // segment_size))
    return HEADER_BYTES + plaintext_size + segments * TAG_BYTES


def plaintext_size(container_size: int, segment_size: int = SEGMENT_BYTES) -> int:
    """Inverse of `encrypted_size`: the size of the clear text a container holds."""
    payload = container_size - HEADER_BYTES
    segments = max(1, -(-payload // (segment_size + TAG_BYTES)))
    return payload - segments * TAG_BYTES


def _nonce(prefix: bytes, counter: int, last: bool) -> bytes:
    return prefix + struct.pack(">IB", counter, 1 if last else 0)


def _cipher(dek: bytes) -> AESGCM:
    if len(dek) != DEK_BYTES:
        raise ValueError("a data key is 32 bytes")
    return AESGCM(dek)


async def _segments(chunks: AsyncIterable[bytes], size: int) -> AsyncIterator[tuple[bytes, bool]]:
    """Cut the stream in `size` bytes; flags the last one (possibly empty, never otherwise)."""
    buffer = bytearray()
    pending: bytes | None = None
    async for chunk in chunks:
        buffer += chunk
        while len(buffer) > size:  # strictly more: the last segment is only known at the end
            if pending is not None:
                yield pending, False
            pending = bytes(buffer[:size])
            del buffer[:size]
    if pending is not None and buffer:
        yield pending, False
        pending = None
    if pending is not None:  # the stream ended exactly on a segment boundary
        yield pending, True
    else:
        yield bytes(buffer), True


async def encrypt_stream(
    dek: bytes,
    chunks: AsyncIterable[bytes],
    *,
    context: bytes,
    segment_size: int = SEGMENT_BYTES,
) -> AsyncIterator[bytes]:
    """Container bytes for the clear `chunks`; a fresh nonce prefix per call."""
    cipher = _cipher(dek)
    if not 0 < segment_size <= _MAX_SEGMENT:
        raise ValueError("invalid segment size")
    prefix = os.urandom(PREFIX_BYTES)
    header = MAGIC + bytes([VERSION]) + struct.pack(">I", segment_size) + prefix
    aad = header + context
    yield header
    counter = 0
    async for segment, last in _segments(chunks, segment_size):
        if counter > _MAX_COUNTER:
            raise EnvelopeError("stream too long")
        yield cipher.encrypt(_nonce(prefix, counter, last), segment, aad)
        counter += 1


async def _read_exactly(source: AsyncIterator[bytes], buffer: bytearray, count: int) -> bool:
    """Fill `buffer` to `count` bytes; False when the stream ends first."""
    while len(buffer) < count:
        try:
            buffer += await anext(source)
        except StopAsyncIteration:
            return False
    return True


def _parse(header: bytes) -> tuple[int, bytes]:
    """(segment size, nonce prefix) of a container."""
    if len(header) != HEADER_BYTES or header[:4] != MAGIC or header[4] != VERSION:
        raise EnvelopeError("not a Kimoko container")
    (segment_size,) = struct.unpack(">I", header[5:9])
    if not 0 < segment_size <= _MAX_SEGMENT:
        raise EnvelopeError("invalid segment size")
    return segment_size, header[9:]


def decrypt_segments(
    dek: bytes, header: bytes, data: bytes, *, first: int, final: bool, context: bytes
) -> bytes:
    """Clear text of consecutive whole segments, the first of index `first`; `final` when `data`
    ends the container. For a read at any position of a large object (E13.4b)."""
    cipher = _cipher(dek)
    segment_size, prefix = _parse(header)
    full, clear = segment_size + TAG_BYTES, bytearray()
    for index, start in enumerate(range(0, len(data), full)):
        last = final and start + full >= len(data)
        try:
            nonce = _nonce(prefix, first + index, last)
            clear += cipher.decrypt(nonce, data[start : start + full], header + context)
        except InvalidTag:
            raise EnvelopeError("authentication failed") from None
    return bytes(clear)


async def decrypt_stream(
    dek: bytes, chunks: AsyncIterable[bytes], *, context: bytes
) -> AsyncIterator[bytes]:
    """Clear text of a container; a segment is yielded only once authenticated."""
    cipher = _cipher(dek)
    source = aiter(chunks)
    buffer = bytearray()
    if not await _read_exactly(source, buffer, HEADER_BYTES):
        raise EnvelopeError("truncated header")
    header = bytes(buffer[:HEADER_BYTES])
    del buffer[:HEADER_BYTES]
    segment_size, prefix = _parse(header)
    aad = header + context
    full = segment_size + TAG_BYTES
    counter = 0
    while True:
        # A segment is the last one when no byte follows it; read one byte beyond to know.
        more = await _read_exactly(source, buffer, full + 1)
        last = not more
        if last and not buffer:
            raise EnvelopeError("truncated: no final segment")
        take = min(len(buffer), full)
        segment = bytes(buffer[:take])
        del buffer[:take]
        if len(segment) < TAG_BYTES:
            raise EnvelopeError("truncated segment")
        try:
            yield cipher.decrypt(_nonce(prefix, counter, last), segment, aad)
        except InvalidTag:
            raise EnvelopeError("authentication failed") from None
        if last:
            return
        counter += 1
