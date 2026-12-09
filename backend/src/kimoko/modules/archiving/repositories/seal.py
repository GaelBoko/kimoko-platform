"""`app.page_key` and `app.page_seal` (DATABASE_DESIGN.md §10). The only code of `archiving` that
knows the tables. Both are written once, in the transaction that archives the page (E5.4b)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["insert_page_key", "insert_page_seal"]

_INSERT_KEY = text(
    "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
    " VALUES (:page, :org, :kek_ref, :wrapped)"
)
_INSERT_SEAL = text(
    "INSERT INTO app.page_seal (page_id, organization_id, manifest_file_id, manifest_sha256,"
    " manifest_version, sealed_at, sealed_by, audit_entry_id)"
    " VALUES (:page, :org, :manifest, :sha256, :version, :at, :by, :audit)"
)


async def insert_page_key(
    session: AsyncSession, organization_id: UUID, page_id: UUID, *, kek_ref: str, wrapped_dek: bytes
) -> None:
    await session.execute(
        _INSERT_KEY,
        {"page": page_id, "org": organization_id, "kek_ref": kek_ref, "wrapped": wrapped_dek},
    )


async def insert_page_seal(
    session: AsyncSession,
    organization_id: UUID,
    page_id: UUID,
    *,
    manifest_file_id: UUID,
    manifest_sha256: str,
    manifest_version: int,
    sealed_at: datetime,
    sealed_by: UUID,
    audit_entry_id: UUID,
) -> None:
    await session.execute(
        _INSERT_SEAL,
        {
            "page": page_id,
            "org": organization_id,
            "manifest": manifest_file_id,
            "sha256": manifest_sha256,
            "version": manifest_version,
            "at": sealed_at,
            "by": sealed_by,
            "audit": audit_entry_id,
        },
    )
