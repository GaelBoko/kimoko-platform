"""Streaming AES-GCM container (E3.2; docs/storage-format.md)."""

from __future__ import annotations

import os
import struct
from collections.abc import AsyncIterator

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kimoko.modules.storage.domain.envelope import (
    HEADER_BYTES,
    SEGMENT_BYTES,
    EnvelopeError,
    decrypt_stream,
    encrypt_stream,
    encrypted_size,
    plaintext_size,
)

DEK = bytes(range(32))
CONTEXT = b"org/working/abc.bin"
SMALL = 16  # tiny segments exercise every boundary cheaply


async def stream(data: bytes, step: int = 7) -> AsyncIterator[bytes]:
    for start in range(0, len(data), step):
        yield data[start : start + step]


async def collect(chunks: AsyncIterator[bytes]) -> bytes:
    return b"".join([chunk async for chunk in chunks])


async def seal(data: bytes, *, segment: int = SMALL, context: bytes = CONTEXT) -> bytes:
    return await collect(encrypt_stream(DEK, stream(data), context=context, segment_size=segment))


async def open_(blob: bytes, *, key: bytes = DEK, context: bytes = CONTEXT, step: int = 5) -> bytes:
    return await collect(decrypt_stream(key, stream(blob, step), context=context))


@pytest.mark.parametrize("size", [0, 1, 15, 16, 17, 31, 32, 33, 48, 100])
async def test_round_trip_around_segment_boundaries(size: int):
    data = os.urandom(size)
    blob = await seal(data)
    assert len(blob) == encrypted_size(size, SMALL)
    assert await open_(blob) == data


async def test_default_segments_are_64_kib():
    data = os.urandom(SEGMENT_BYTES * 2 + 5)
    blob = await collect(encrypt_stream(DEK, stream(data, 100_000), context=CONTEXT))
    assert struct.unpack(">I", blob[5:9])[0] == SEGMENT_BYTES
    assert len(blob) == encrypted_size(len(data))
    assert await open_(blob, step=100_000) == data


async def test_the_clear_text_is_not_in_the_container():
    blob = await seal(b"SECRET-CONTENT-" * 4)
    assert b"SECRET" not in blob
    assert blob[:4] == b"KMKE"


async def test_two_encryptions_differ():
    assert await seal(b"same") != await seal(b"same")


async def test_wrong_key_or_context_fails():
    blob = await seal(b"x" * 40)
    with pytest.raises(EnvelopeError):
        await open_(blob, key=bytes(32))
    with pytest.raises(EnvelopeError):
        await open_(blob, context=b"another/key")


async def test_every_flipped_byte_is_detected():
    blob = await seal(b"y" * 40)
    for position in range(len(blob)):
        altered = bytearray(blob)
        altered[position] ^= 1
        with pytest.raises(EnvelopeError):
            await open_(bytes(altered))


async def test_truncation_reordering_and_extension_are_detected():
    blob = await seal(b"z" * 64)  # four full segments, the fourth one flagged last
    full = SMALL + 16
    segments = [blob[HEADER_BYTES + i * full : HEADER_BYTES + (i + 1) * full] for i in range(3)]
    last = blob[HEADER_BYTES + 3 * full :]
    header = blob[:HEADER_BYTES]
    assert await open_(header + b"".join(segments) + last) == b"z" * 64
    for bad in (
        header + b"".join(segments),  # last segment dropped
        header + b"".join(segments[:2]) + last,  # middle dropped
        header + segments[1] + segments[0] + b"".join(segments[2:]) + last,  # reordered
        header + b"".join(segments) + segments[0] + last,  # duplicated
        header + b"".join(segments) + last + b"\x00",  # trailing byte
        header,  # nothing after the header
        header[:10],  # cut header
        b"",
    ):
        with pytest.raises(EnvelopeError):
            await open_(bad)


async def test_foreign_data_is_not_a_container():
    with pytest.raises(EnvelopeError):
        await open_(b"%PDF-1.7 " + os.urandom(100))


async def test_a_short_key_is_refused_on_first_use():
    with pytest.raises(ValueError, match="32 bytes"):
        await collect(encrypt_stream(b"short", stream(b"x"), context=b""))


@settings(max_examples=60, deadline=None)
@given(data=st.binary(max_size=300), step=st.integers(1, 40), segment=st.integers(1, 64))
async def test_round_trip_property(data: bytes, step: int, segment: int):
    blob = await collect(
        encrypt_stream(DEK, stream(data, step), context=CONTEXT, segment_size=segment)
    )
    assert len(blob) == encrypted_size(len(data), segment)
    assert await open_(blob, step=step) == data


@pytest.mark.parametrize("size", [0, 1, 65_535, 65_536, 65_537, 3 * 65_536])
def test_the_clear_size_is_recovered_from_the_container_size(size: int) -> None:
    assert plaintext_size(encrypted_size(size)) == size
