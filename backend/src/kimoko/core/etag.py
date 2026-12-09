"""Strong ETag and `If-Match` of editable resources (API_SPECIFICATION.md §5.3, API-03).

The ETag is derived from `(id, updated_at)` of the root resource: a page includes its blocks, so
changing a block changes the ETag of its page (the service touches the page). A `PATCH` or `DELETE`
without `If-Match` is `428 PRECONDITION_REQUIRED`; with another value, `412 VERSION_CONFLICT`
carrying the current ETag as `server_version`.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.hashing import sha256_hex

__all__ = ["check_if_match", "etag_of"]


def etag_of(resource_id: UUID, updated_at: datetime) -> str:
    return f'"{sha256_hex(f"{resource_id}:{updated_at.isoformat()}".encode())[:32]}"'


def check_if_match(if_match: str | None, current: str) -> None:
    if if_match is None or not if_match.strip():
        raise KimokoError(ErrorCode.PRECONDITION_REQUIRED)
    if if_match.strip() != current:
        raise KimokoError(ErrorCode.VERSION_CONFLICT, extensions={"server_version": current})
