"""The public notice of withdrawn pages (H-02, E12.4b2), for the publisher: it puts the notice in
place of the public page (`publication.on_page_withdrawn`) and again on a rebuild.

No rights check: the publisher is the system actor, in a `UnitOfWork` of the organisation (RLS,
INV-5). Only the notice is read, never the reason text nor the content of the page.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from kimoko.core.db import UnitOfWork
from kimoko.modules.archiving.repositories import withdrawals

__all__ = ["read_withdrawal_notices"]


async def read_withdrawal_notices(
    uow: UnitOfWork, organization_id: UUID, page_ids: Sequence[UUID]
) -> dict[UUID, str]:
    """The public notice of each page among `page_ids` whose withdrawal is executed."""
    return await withdrawals.executed_notices(uow.session, organization_id, list(page_ids))
