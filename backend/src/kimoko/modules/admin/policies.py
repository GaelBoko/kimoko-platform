"""Authorisation rules of module `admin`, registered with `AccessPolicy` (SECURITY_MODEL.md §6).

`audit.verify` on an `AuditChain`: grant `all` (org_admin) reaches the chain of the active
organisation only; grant `platform_chain` (platform_operator) reaches the `platform` chain only,
from the platform context (DB-04). Any other pairing is refused (INV-5).
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, Uuid, column, false, or_

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.admin.domain.chains import AuditChain


class AuditChainRule:
    @property
    def read_permission(self) -> Permission | None:
        return None  # refusing `audit.verify` hides nothing: the chain of a context is known

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if not isinstance(resource, AuditChain):
            return False
        if grant is Grant.ALL:
            return (
                context.kind is ContextKind.ORGANIZATION
                and resource.organization_id == context.organization_id
            )
        if grant is Grant.PLATFORM_CHAIN:
            return context.kind is ContextKind.PLATFORM and resource.is_platform
        return False

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        """Rows carrying `organization_id` (journal, reports) whose chain the grants reach."""
        organization = column("organization_id", Uuid())
        allowed: list[ColumnElement[bool]] = []
        if Grant.ALL in grants and context.kind is ContextKind.ORGANIZATION:
            allowed.append(organization == context.organization_id)
        if Grant.PLATFORM_CHAIN in grants and context.kind is ContextKind.PLATFORM:
            allowed.append(organization.is_(None))
        return or_(*allowed) if allowed else false()


def register_policies(registry: PolicyRegistry) -> None:
    registry.register([Permission.AUDIT_VERIFY], AuditChainRule())
