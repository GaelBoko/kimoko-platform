"""The data key of an archived page, read to open its files (E6.1b; ADR 0006, 0035).

The row of `page_key` is written by `archiving` when the page is sealed; a service that must read
the page afterwards (the recognised text, derived files) asks for the clear key here, for one
operation. A page whose key was shredded (H-02) or that has none is unreadable: `KeyProviderError`.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from kimoko.core.db import UnitOfWork
from kimoko.modules.storage.domain.keys_provider import KeyProvider, KeyProviderError

__all__ = ["PageKeys"]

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
