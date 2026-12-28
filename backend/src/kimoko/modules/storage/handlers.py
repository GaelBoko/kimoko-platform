"""Event handlers of module `storage` (ARCH-02), loaded by every worker through `blueprint`.

`storage.on_page_withdrawn` (queue `default`; E12.4c, ADR 0091) erases the key of a withdrawn page
when its request asks for it (`crypto_shred`, H-02, DB-15), after the withdrawal is committed: the
archived files stay in the bucket `archive` (INV-1, Object Lock) and can no longer be read.

`PageWithdrawn` belongs to `archiving`, a higher layer: it is looked up by name in the event
registry (`core.events.event_class`), so that `storage` never imports `archiving`.
"""

from __future__ import annotations

from uuid import UUID

import procrastinate
import structlog

from kimoko.core.audit import AuditActor
from kimoko.core.db import UnitOfWork
from kimoko.core.events import DomainEvent, event_class
from kimoko.core.handlers import ReceivedEvent, event_handler
from kimoko.modules.storage.services.page_keys import PageKeyShredding

__all__ = ["CRYPTO_SHRED_ACTOR", "blueprint", "on_page_withdrawn"]

blueprint = procrastinate.Blueprint()
_log = structlog.get_logger(__name__)
CRYPTO_SHRED_ACTOR = AuditActor.system_actor("system:crypto-shred")


@event_handler(
    blueprint, event_class("PageWithdrawn"), name="storage.on_page_withdrawn", queue="default"
)
async def on_page_withdrawn(uow: UnitOfWork, received: ReceivedEvent[DomainEvent]) -> None:
    assert received.organization_id is not None  # a page belongs to an organisation
    payload = received.event.payload()
    if payload.get("crypto_shred") is not True:
        return  # a withdrawal without erasure keeps the key: the approvers still read the page
    decided_by = received.actor.user_id
    if decided_by is None:  # the second approval executes the withdrawal: always a person
        raise RuntimeError("storage.on_page_withdrawn: a withdrawal is decided by a person")
    erased = await PageKeyShredding().shred(
        uow,
        CRYPTO_SHRED_ACTOR,
        received.organization_id,
        page_id=received.event.aggregate_id,
        document_id=UUID(str(payload["document_id"])),
        withdrawal_id=UUID(str(payload["withdrawal_id"])),
        shredded_by=decided_by,
    )
    _log.info(
        "page_key_shredded" if erased else "page_key_already_shredded",
        page_id=str(received.event.aggregate_id),
    )
