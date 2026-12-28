"""`app.page_key`, its erasure (DATABASE_DESIGN.md §10; H-02, E12.4c).

A key is erased once (`trg_page_key_shred_once`) and only for a withdrawn page whose executed
request asks for it (`trg_page_key_shred_allowed`, ADR 0091). The row stays: it is the trace that
the page had a key and when it was erased.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["is_shredded", "shred"]

_SHRED = text(
    "UPDATE app.page_key SET wrapped_dek = NULL, shredded_at = :at, shredded_by = :by"
    " WHERE page_id = :page AND organization_id = :org AND wrapped_dek IS NOT NULL"
    " RETURNING page_id"
)
_SHREDDED = text(
    "SELECT 1 FROM app.page_key"
    " WHERE page_id = :page AND organization_id = :org AND wrapped_dek IS NULL"
)


async def shred(
    session: AsyncSession, organization_id: UUID, page_id: UUID, *, by: UUID, at: datetime
) -> bool:
    """`True` if the key was erased now; `False` if it was already, or the page has none."""
    found = await session.execute(
        _SHRED, {"page": page_id, "org": organization_id, "by": by, "at": at}
    )
    return found.first() is not None


async def is_shredded(session: AsyncSession, organization_id: UUID, page_id: UUID) -> bool:
    found = await session.execute(_SHREDDED, {"page": page_id, "org": organization_id})
    return found.first() is not None
