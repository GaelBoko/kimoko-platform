"""Domain events emitted by module `identity` (ARCHITECTURE.md §11; identifiers only)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.core.events import DomainEvent


@dataclass(frozen=True, kw_only=True, slots=True)
class ActiveAccountInvited(DomainEvent):
    """`POST /organizations/{id}/invitations` for an account that has finished its setup
    (E2.6c): Keycloak sends it nothing, so `identity.on_active_account_invited` tells it by
    e-mail that an invitation waits in the application."""

    event_type = "ActiveAccountInvited"
    aggregate_type = "invitation"
    aggregate_field = "invitation_id"

    invitation_id: UUID
