"""The data key of an archived page, read to open its files (E6.1b; ADR 0006, 0035).

The row of `page_key` is written by `archiving` when the page is sealed; a service that must read
the page afterwards (the recognised text, derived files) asks for the clear key here, for one
operation. A page whose key was shredded (H-02) or that has none is unreadable: `KeyProviderError`.

`PageKeyShredding` erases the key of a withdrawn page (E12.4c, ADR 0091): `wrapped_dek` set to
NULL, `PAGE_CRYPTO_SHREDDED` journaled and `PageCryptoShredded` announced in the same transaction.
The KEK of the organisation is not involved: the wrapped key was the only copy of the page's key.
Run again, it finds the key erased and does nothing.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from kimoko.core import clock
from kimoko.core.audit import AuditActor, AuditLog, AuditOperation
from kimoko.core.db import UnitOfWork
from kimoko.core.events import Outbox
from kimoko.modules.storage.domain.keys_provider import KeyProvider, KeyProviderError
from kimoko.modules.storage.events import PageCryptoShredded
from kimoko.modules.storage.repositories import page_keys

__all__ = ["PageKeyShredding", "PageKeys", "page_key_shredded"]

_SELECT = text(
    "SELECT kek_ref, wrapped_dek FROM app.page_key"
    " WHERE page_id = :page AND organization_id = :org AND wrapped_dek IS NOT NULL"
)


class PageKeys:
    def __init__(self, provider: KeyProvider) -> None:
        self._provider = provider

    async def dek(self, uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> bytes:
        row = (
            await uow.session.execute(_SELECT, {"page": page_id, "org": organization_id})
        ).first()
        if row is None:
            raise KeyProviderError("the page has no key")
        return await self._provider.unwrap(organization_id, bytes(row.wrapped_dek), row.kek_ref)


class PageKeyShredding:
    """The cryptographic erasure of a withdrawn page (H-02, DB-15). The database refuses it for
    any other page (`trg_page_key_shred_allowed`)."""

    def __init__(self, outbox: Outbox | None = None) -> None:
        self._outbox = outbox or Outbox()

    async def shred(
        self,
        uow: UnitOfWork,
        actor: AuditActor,
        organization_id: UUID,
        *,
        page_id: UUID,
        document_id: UUID,
        withdrawal_id: UUID,
        shredded_by: UUID,
    ) -> bool:
        """`True` if the key was erased now, `False` if it already was or the page has none."""
        erased = await page_keys.shred(
            uow.session, organization_id, page_id, by=shredded_by, at=clock.now()
        )
        if not erased:
            return False
        await AuditLog().append(
            uow,
            actor,
            AuditOperation.PAGE_CRYPTO_SHREDDED,
            "page",
            page_id,
            {"withdrawal_id": str(withdrawal_id), "document_id": str(document_id)},
        )
        await self._outbox.add(
            uow, actor, PageCryptoShredded(page_id=page_id, withdrawal_id=withdrawal_id)
        )
        return True


async def page_key_shredded(uow: UnitOfWork, organization_id: UUID, page_id: UUID) -> bool:
    """Whether the key of the page was erased (its archived files are unreadable for good)."""
    return await page_keys.is_shredded(uow.session, organization_id, page_id)
