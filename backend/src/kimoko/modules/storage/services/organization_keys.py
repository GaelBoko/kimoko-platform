"""The organisation's data key (DEK), created on first use (H-32, ADR 0021).

Stored wrapped in `app.organization_key`; the clear key lives in memory for one operation.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from kimoko.core.db import UnitOfWork
from kimoko.modules.storage.domain.keys_provider import KeyProvider

__all__ = ["OrganizationKeys"]

_SELECT = text("SELECT kek_ref, wrapped_dek FROM app.organization_key WHERE organization_id = :org")
# Two creations at once: one row wins, the other reads it (the loser's key is dropped unused).
_INSERT = text(
    "INSERT INTO app.organization_key (organization_id, kek_ref, wrapped_dek)"
    " VALUES (:org, :kek_ref, :wrapped) ON CONFLICT (organization_id) DO NOTHING"
)


class OrganizationKeys:
    def __init__(self, provider: KeyProvider) -> None:
        self._provider = provider

    async def dek(self, uow: UnitOfWork, organization_id: UUID, *, create: bool = True) -> bytes:
        """The organisation's key; `create=False` refuses to make one (untrusted id)."""
        session = uow.session
        row = (await session.execute(_SELECT, {"org": organization_id})).first()
        if row is None and not create:
            raise LookupError("no key for this organisation")
        if row is None:
            key = await self._provider.generate_data_key(organization_id)
            await session.execute(
                _INSERT,
                {"org": organization_id, "kek_ref": key.kek_ref, "wrapped": key.wrapped},
            )
            row = (await session.execute(_SELECT, {"org": organization_id})).one()
        return await self._provider.unwrap(organization_id, bytes(row.wrapped_dek), row.kek_ref)
