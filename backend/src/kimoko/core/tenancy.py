"""`TenantContext`: who acts, for which organisation, with which roles (ARCHITECTURE.md §7, §8).

Built once per request by the authentication dependency (`identity`, E1.3b) or per task from its
payload (§8.2), then injected into services and `AccessPolicy`. There is no default context and
no implicit access: a service that receives no context fails (SECURITY_MODEL.md §6.2, INV-5).

Three kinds, mirroring the database scopes of `core.db.DbScope`:

- `organization`: a member acting in the active organisation (`X-Organization-Id`); `roles` are
  the codes of their active `membership_role` rows in that organisation, loaded from the
  database, never from the token (SECURITY_MODEL.md §4.3);
- `platform`: a holder of a platform role, without organisation (DB-04): no content table;
- `system`: a named system actor (`system:publisher`, `system:ingest`) acting for an
  organisation, with permissions explicitly listed in `core.security` (§6.3).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, Self
from uuid import UUID

from kimoko.core.db import DbScope

_SYSTEM_ACTOR: Final = re.compile(r"^system:[a-z][a-z0-9_-]*$")


class ContextKind(StrEnum):
    ORGANIZATION = "organization"
    PLATFORM = "platform"
    SYSTEM = "system"


class MissingTenantContextError(RuntimeError):
    """A service was called without a context: a defect, never an access by default."""


@dataclass(frozen=True, slots=True)
class TenantContext:
    kind: ContextKind
    organization_id: UUID | None
    user_id: UUID | None
    roles: frozenset[str]
    mfa: bool = False  # second factor attested by the access token (H-26, SEC-01)
    system_actor: str | None = None

    def __post_init__(self) -> None:
        if self.kind is ContextKind.PLATFORM:
            if self.organization_id is not None or self.user_id is None:
                raise ValueError("A platform context has a user and no organisation (DB-04)")
        elif self.organization_id is None:
            raise ValueError("An organisation or system context needs an organisation (INV-5)")
        if self.kind is ContextKind.SYSTEM:
            if self.user_id is not None or self.roles or self.mfa:
                raise ValueError("A system actor has neither user, roles nor second factor")
            if self.system_actor is None or not _SYSTEM_ACTOR.fullmatch(self.system_actor):
                raise ValueError("A system actor is named `system:<name>` (SECURITY_MODEL §6.3)")
        else:
            if self.user_id is None:
                raise ValueError("A member context has a user")
            if self.system_actor is not None:
                raise ValueError("Only a system context names a system actor")

    @classmethod
    def for_member(
        cls, organization_id: UUID, user_id: UUID, roles: Iterable[str], *, mfa: bool
    ) -> Self:
        return cls(ContextKind.ORGANIZATION, organization_id, user_id, frozenset(roles), mfa)

    @classmethod
    def for_platform(cls, user_id: UUID, roles: Iterable[str], *, mfa: bool) -> Self:
        return cls(ContextKind.PLATFORM, None, user_id, frozenset(roles), mfa)

    @classmethod
    def for_system(cls, organization_id: UUID, actor: str) -> Self:
        return cls(ContextKind.SYSTEM, organization_id, None, frozenset(), system_actor=actor)

    def db_scope(self) -> DbScope:
        """Transaction scope read by the RLS policies (`UnitOfWork`, DATABASE_DESIGN.md §4)."""
        if self.kind is ContextKind.PLATFORM:
            return DbScope.for_platform(self.user_id)
        assert self.organization_id is not None  # checked in __post_init__
        return DbScope.for_organization(self.organization_id, self.user_id)


def require_context(context: TenantContext | None) -> TenantContext:
    """First step of every service (SECURITY_MODEL.md §6.2): no context, no access."""
    if not isinstance(context, TenantContext):
        raise MissingTenantContextError("TenantContext required (INV-5)")
    return context
