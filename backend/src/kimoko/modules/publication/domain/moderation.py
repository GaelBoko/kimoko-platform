"""Moderation by the platform operator (API-11, H-12; E13.5c, ADR 0095).

`PlatformPublicationTarget` is the resource of `publication.suspend` in the platform context: a
publication located by `app.platform_publication_locate` or `app.platform_publication_find`, of
which the operator knows the identifier, the organisation and the state only (INV-9). Only a
publication in force (`published` or `suspended`) is located: any other is `404`.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from kimoko.modules.publication.domain.publication_state import PublicationState

__all__ = ["MODERATED_STATES", "PlatformPublicationTarget"]

MODERATED_STATES = frozenset({PublicationState.PUBLISHED, PublicationState.SUSPENDED})


@dataclass(frozen=True, slots=True)
class PlatformPublicationTarget:
    publication_id: UUID
    organization_id: UUID
    state: PublicationState
