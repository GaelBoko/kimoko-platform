"""`app.page_key` and `app.page_seal` (DATABASE_DESIGN.md §10). The only code of `archiving` that
knows the tables. Both are written once, in the transaction that archives the page (E5.4b)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "SealRecord",
    "insert_page_key",
    "insert_page_seal",
    "lock_verification",
    "manifest_files",
    "read_page_key",
    "read_page_seal",
    "sealed_by",
]

_INSERT_KEY = text(
    "INSERT INTO app.page_key (page_id, organization_id, kek_ref, wrapped_dek)"
    " VALUES (:page, :org, :kek_ref, :wrapped)"
)
_INSERT_SEAL = text(
    "INSERT INTO app.page_seal (page_id, organization_id, manifest_file_id, manifest_sha256,"
    " manifest_version, sealed_at, sealed_by, audit_entry_id)"
    " VALUES (:page, :org, :manifest, :sha256, :version, :at, :by, :audit)"
)

_SIGNER = text(
    "SELECT sealed_by FROM app.page_seal WHERE page_id = :page AND organization_id = :org"
)


async def sealed_by(session: AsyncSession, organization_id: UUID, page_id: UUID) -> UUID | None:
    """Who sealed the page; `None` if it has no seal."""
    found = await session.execute(_SIGNER, {"page": page_id, "org": organization_id})
    return found.scalar_one_or_none()


_READ_SEAL = text(
    "SELECT manifest_sha256, manifest_version, sealed_at, sealed_by, manifest_file_id"
    " FROM app.page_seal WHERE page_id = :page AND organization_id = :org"
)
_READ_KEY = text(
    "SELECT kek_ref, wrapped_dek FROM app.page_key"
    " WHERE page_id = :page AND organization_id = :org AND wrapped_dek IS NOT NULL"
)
_MANIFESTS = text(
    "SELECT page_id, manifest_file_id FROM app.page_seal"
    " WHERE organization_id = :org AND page_id = ANY(:pages)"
)
# `page_seal` is append-only (no UPDATE right, so no row lock): an advisory lock instead.
_LOCK_VERIFICATION = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")


@dataclass(frozen=True, slots=True)
class SealRecord:
    manifest_sha256: str
    manifest_version: int
    sealed_at: datetime
    sealed_by: UUID
    manifest_file_id: UUID


async def read_page_seal(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> SealRecord | None:
    found = await session.execute(_READ_SEAL, {"page": page_id, "org": organization_id})
    row = found.one_or_none()
    if row is None:
        return None
    return SealRecord(
        row.manifest_sha256,
        row.manifest_version,
        row.sealed_at,
        row.sealed_by,
        row.manifest_file_id,
    )


async def read_page_key(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> tuple[str, bytes] | None:
    """(kek_ref, wrapped key) of the page; `None` if it has none left (erased, H-02)."""
    row = (
        await session.execute(_READ_KEY, {"page": page_id, "org": organization_id})
    ).one_or_none()
    return None if row is None else (row.kek_ref, bytes(row.wrapped_dek))


async def manifest_files(
    session: AsyncSession, organization_id: UUID, page_ids: list[UUID]
) -> dict[UUID, UUID]:
    """The manifest file of each sealed page of `page_ids`."""
    rows = (await session.execute(_MANIFESTS, {"org": organization_id, "pages": page_ids})).all()
    return {row.page_id: row.manifest_file_id for row in rows}


async def lock_verification(session: AsyncSession, page_id: UUID) -> None:
    """One verification of a page at a time, until the end of the transaction."""
    await session.execute(_LOCK_VERIFICATION, {"key": f"seal-verification:{page_id}"})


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
