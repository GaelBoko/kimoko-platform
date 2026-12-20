"""The "suite" link between documents (DOM-02, H-10; pure: no I/O).

A document may continue another one of its organisation. Following the links from a document must
never lead back to it: a chain is a line, not a loop.
"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = ["cycle_error", "would_close_a_cycle"]


def would_close_a_cycle(document_id: UUID, target_chain: Iterable[UUID]) -> bool:
    """`target_chain` is the target and every document it continues in turn. Making
    `document_id` continue the target closes a loop when the chain already contains it (this
    covers the self-reference, a chain of one)."""
    return any(step == document_id for step in target_chain)


def cycle_error() -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR,
        field_errors=[FieldError("continues_document_id", "CYCLE", "cycle")],
    )
