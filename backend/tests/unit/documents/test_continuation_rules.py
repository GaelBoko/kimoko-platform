"""The chain of continuations never loops (E8.4; DOM-02, H-10)."""

from __future__ import annotations

from uuid import UUID

from kimoko.core.errors import ErrorCode
from kimoko.modules.documents.domain.continuation import cycle_error, would_close_a_cycle

A, B, C = (UUID(int=n) for n in (1, 2, 3))


def test_a_document_cannot_continue_itself():
    assert would_close_a_cycle(A, [A])


def test_a_loop_of_two_and_of_three_is_refused():
    assert would_close_a_cycle(A, [B, A])  # B already continues A
    assert would_close_a_cycle(A, [C, B, A])  # C continues B continues A


def test_a_line_is_accepted():
    assert not would_close_a_cycle(A, [B, C])
    assert not would_close_a_cycle(A, [])


def test_the_error_is_a_validation_error_on_the_link():
    error = cycle_error()
    assert error.code is ErrorCode.VALIDATION_ERROR
    assert [(f.field, f.code) for f in error.field_errors] == [("continues_document_id", "CYCLE")]


def test_the_trigger_message_gives_the_same_422_as_the_service():
    from kimoko.core.errors import translate_database_error

    translated = translate_database_error("P0001", "continuation_cycle")
    assert translated.known
    assert translated.error.code is ErrorCode.VALIDATION_ERROR
    assert [(f.field, f.code) for f in translated.error.field_errors] == [
        ("continues_document_id", "CYCLE")
    ]
