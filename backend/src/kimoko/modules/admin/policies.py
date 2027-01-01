"""Authorisation rules of module `admin`, registered with `AccessPolicy` (SECURITY_MODEL.md §6).

`audit.verify` on an `AuditChain`: grant `all` (org_admin) reaches the chain of the active
organisation only; grant `platform_chain` (platform_operator) reaches the `platform` chain only,
from the platform context (DB-04). Any other pairing is refused (INV-5).

`audit.read` and `platform.metrics.read` (E13.5b, ADR 0094): grant `aggregate` reaches
`PLATFORM_AGGREGATES` only, from the platform context only.

`audit.read` on the `AuditChain` of the active organisation (`GET /audit`, E13.1a): grant `all`,
narrowed to `JOURNAL_READER_ROLES`. The matrix also grants `all` to `archivist`; the endpoint
stays closed to that role until the decision is taken (ADR 0099, hypothesis: most restrictive).
"""

from __future__ import annotations

from typing import Final

from sqlalchemy import ColumnElement, Uuid, column, false, or_, true

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.admin.domain.chains import AuditChain
from kimoko.modules.admin.domain.supervision import PlatformAggregates

# ADR 0099: who reads the whole journal of the organisation. Add "archivist" to follow the cell.
JOURNAL_READER_ROLES: Final = frozenset({"org_admin"})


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


class PlatformAggregatesRule:
    @property
    def read_permission(self) -> Permission | None:
        return None  # the aggregates exist for every platform context: nothing to hide

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if isinstance(resource, PlatformAggregates):
            return grant is Grant.AGGREGATE and context.kind is ContextKind.PLATFORM
        return grant is Grant.ALL

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        """No row is filtered by an aggregate grant; `all` keeps the default (everything)."""
        return true() if Grant.ALL in grants else false()


class AuditReadRule:
    """`audit.read`: the journal of the active organisation, or the platform aggregates."""

    _aggregates = PlatformAggregatesRule()

    @property
    def read_permission(self) -> Permission | None:
        return None  # an organisation always has a journal: refusing it hides nothing

    @staticmethod
    def _reads_journal(context: TenantContext) -> bool:
        return context.kind is ContextKind.ORGANIZATION and not JOURNAL_READER_ROLES.isdisjoint(
            context.roles
        )

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if isinstance(resource, PlatformAggregates):
            return self._aggregates.allows(context, grant, resource)
        return (
            isinstance(resource, AuditChain)
            and grant is Grant.ALL
            and self._reads_journal(context)
            and resource.organization_id == context.organization_id
        )

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        """Journal rows (`audit_log.organization_id`) that the context reads (INV-4)."""
        if Grant.ALL in grants and self._reads_journal(context):
            return column("organization_id", Uuid()) == context.organization_id
        return false()


def register_policies(registry: PolicyRegistry) -> None:
    registry.register([Permission.AUDIT_VERIFY], AuditChainRule())
    registry.register([Permission.AUDIT_READ], AuditReadRule())
    registry.register([Permission.PLATFORM_METRICS_READ], PlatformAggregatesRule())
