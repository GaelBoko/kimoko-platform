"""`app.consent` (DATABASE_DESIGN.md §9). The only code that knows the table. No rights here: the
caller checked them on the page. A row of a block also carries its page.

Deletion exists for drafts only (ADR 0026): `trg_a_consent_immutable` refuses it as soon as the
page is no longer in construction.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.modules.provenance.domain.consents import NewConsent

__all__ = ["ConsentRecord", "delete", "get", "insert", "of_page", "of_pages", "revoke"]


@dataclass(frozen=True, slots=True)
class ConsentRecord:
    id: UUID
    page_id: UUID
    block_id: UUID | None
    subject_kind: str
    subject_label_enc: bytes
    consent_type: str
    scope: str
    proof_file_id: UUID | None
    declared_by: UUID
    given_at: date | None
    expires_at: date | None
    revoked_at: datetime | None
    local_contexts_label: str | None
    created_at: datetime


_SELECT = (
    "SELECT id, page_id, block_id, subject_kind, subject_label_enc, consent_type::text,"
    " scope::text, proof_file_id, declared_by, given_at, expires_at, revoked_at,"
    " local_contexts_label, created_at FROM app.consent WHERE organization_id = :org"
)
# Fixed fragments only: no input enters these statements.
_OF_PAGE = text(_SELECT + " AND page_id = :page ORDER BY created_at, id")
_GET = text(_SELECT + " AND id = :id")


async def of_page(
    session: AsyncSession, organization_id: UUID, page_id: UUID
) -> list[ConsentRecord]:
    """The consents of a page and of its blocks."""
    rows = await session.execute(_OF_PAGE, {"org": organization_id, "page": page_id})
    return [ConsentRecord(*row) for row in rows.all()]


async def of_pages(
    session: AsyncSession, organization_id: UUID, page_ids: Sequence[UUID]
) -> list[ConsentRecord]:
    """The consents of several pages and of their blocks, in one read."""
    if not page_ids:
        return []
    rows = await session.execute(
        text(_SELECT + " AND page_id = ANY(:pages) ORDER BY page_id, created_at, id"),
        {"org": organization_id, "pages": list(page_ids)},
    )
    return [ConsentRecord(*row) for row in rows.all()]


async def get(
    session: AsyncSession, organization_id: UUID, consent_id: UUID
) -> ConsentRecord | None:
    row = (await session.execute(_GET, {"org": organization_id, "id": consent_id})).first()
    return None if row is None else ConsentRecord(*row)


async def insert(
    session: AsyncSession,
    *,
    consent_id: UUID,
    organization_id: UUID,
    page_id: UUID,
    block_id: UUID | None,
    subject_label_enc: bytes,
    declared_by: UUID,
    created_at: datetime,
    consent: NewConsent,
) -> None:
    await session.execute(
        text(
            "INSERT INTO app.consent (id, organization_id, page_id, block_id, subject_kind,"
            " subject_label_enc, consent_type, scope, proof_file_id, declared_by, given_at,"
            " expires_at, local_contexts_label, created_at) VALUES (:id, :org, :page, :block,"
            " :kind, :label, CAST(:type AS app.consent_type), CAST(:scope AS app.consent_scope),"
            " :proof, :by, :given, :expires, :contexts, :at)"
        ),
        {
            "id": consent_id,
            "org": organization_id,
            "page": page_id,
            "block": block_id,
            "kind": consent.subject_kind,
            "label": subject_label_enc,
            "type": consent.consent_type,
            "scope": consent.scope,
            "proof": consent.proof_file_id,
            "by": declared_by,
            "given": consent.given_at,
            "expires": consent.expires_at,
            "contexts": consent.local_contexts_label,
            "at": created_at,
        },
    )


async def revoke(
    session: AsyncSession,
    organization_id: UUID,
    consent_id: UUID,
    *,
    revoked_by: UUID,
    revoked_at: datetime,
) -> None:
    await session.execute(
        text(
            "UPDATE app.consent SET revoked_at = :at, revoked_by = :by"
            " WHERE organization_id = :org AND id = :id"
        ),
        {"at": revoked_at, "by": revoked_by, "org": organization_id, "id": consent_id},
    )


async def delete(
    session: AsyncSession, organization_id: UUID, page_id: UUID, block_id: UUID | None = None
) -> list[UUID]:
    """The consents of a draft page, or of one of its blocks, that is being deleted. Returns
    their identifiers, for the journal."""
    rows = await session.execute(
        text(
            "DELETE FROM app.consent WHERE organization_id = :org AND page_id = :page"
            " AND (CAST(:block AS uuid) IS NULL OR block_id = CAST(:block AS uuid)) RETURNING id"
        ),
        {"org": organization_id, "page": page_id, "block": block_id},
    )
    return [row[0] for row in rows.all()]


_PROOFS = text(
    "SELECT proof_file_id FROM app.consent"
    " WHERE organization_id = :org AND proof_file_id = ANY(:ids)"
)


async def proofs_among(
    session: AsyncSession, organization_id: UUID, file_ids: Sequence[UUID]
) -> set[UUID]:
    """Those of `file_ids` that a consent keeps as its proof, revoked or not."""
    rows = await session.execute(_PROOFS, {"org": organization_id, "ids": list(file_ids)})
    return {row.proof_file_id for row in rows}
