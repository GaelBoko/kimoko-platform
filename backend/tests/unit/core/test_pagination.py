from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.pagination import (
    DEFAULT_LIMIT,
    MAX_SEARCH_LIMIT,
    CursorCodec,
    CursorPosition,
    Page,
    clamp_limit,
    query_scope,
)

KEY_A = b"a" * 32
KEY_B = b"b" * 32
T0 = datetime(2026, 11, 23, tzinfo=UTC)
SCOPE = query_scope("documents.list", sort="-updated_at", state="archived")
POSITION = CursorPosition(scope=SCOPE, after=("2026-11-23T10:00:00Z", "0193a1b2"))


def _invalid(fn: object) -> None:
    with pytest.raises(KimokoError) as excinfo:
        fn()  # type: ignore[operator]
    assert excinfo.value.code is ErrorCode.INVALID_CURSOR


def test_round_trip():
    codec = CursorCodec([KEY_A])
    with clock.use_clock(clock.FrozenClock(T0)):
        assert codec.decode(codec.encode(POSITION), scope=SCOPE) == POSITION


def test_rotation_accepts_previous_key():
    old = CursorCodec([KEY_A]).encode(POSITION)
    assert CursorCodec([KEY_B, KEY_A]).decode(old, scope=SCOPE) == POSITION
    _invalid(lambda: CursorCodec([KEY_B]).decode(old, scope=SCOPE))


def test_tampered_cursor_is_refused():
    cursor = CursorCodec([KEY_A]).encode(POSITION)
    _, signature = cursor.split(".")
    forged = CursorCodec([KEY_B]).encode(CursorPosition(SCOPE, ("x",))).split(".")[0]
    codec = CursorCodec([KEY_A])
    _invalid(lambda: codec.decode(f"{forged}.{signature}", scope=SCOPE))
    _invalid(lambda: codec.decode("garbage", scope=SCOPE))
    _invalid(lambda: codec.decode("a.b.c", scope=SCOPE))
    _invalid(lambda: codec.decode("!!!.???", scope=SCOPE))
    _invalid(lambda: codec.decode("x" * 5000 + ".y", scope=SCOPE))


def test_cursor_is_bound_to_its_query():
    codec = CursorCodec([KEY_A])
    cursor = codec.encode(POSITION)
    _invalid(lambda: codec.decode(cursor, scope=query_scope("documents.list", sort="title")))


def test_expired_cursor_is_refused():
    frozen = clock.FrozenClock(T0)
    codec = CursorCodec([KEY_A], ttl=timedelta(minutes=10))
    with clock.use_clock(frozen):
        cursor = codec.encode(POSITION)
        frozen.advance(timedelta(minutes=11))
        _invalid(lambda: codec.decode(cursor, scope=SCOPE))


def test_short_or_missing_keys_are_refused():
    with pytest.raises(ValueError, match="least one"):
        CursorCodec([])
    with pytest.raises(ValueError, match="32 bytes"):
        CursorCodec([b"short"])


def test_scope_does_not_keep_raw_search_terms():
    assert "secret" not in query_scope("search", q="secret words")


def test_limits():
    assert clamp_limit(None) == DEFAULT_LIMIT
    assert clamp_limit(200) == 200
    assert clamp_limit(None, maximum=MAX_SEARCH_LIMIT) == DEFAULT_LIMIT
    for bad in (0, 201):
        with pytest.raises(KimokoError) as excinfo:
            clamp_limit(bad)
        assert excinfo.value.code is ErrorCode.VALIDATION_ERROR


def test_page_envelope():
    assert Page[int](items=[1], next_cursor=None).model_dump() == {
        "items": [1],
        "next_cursor": None,
    }
