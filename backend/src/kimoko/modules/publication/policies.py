"""Authorisation rule of module `publication` (SECURITY_MODEL.md §5.3; DOMAIN_MODEL.md DOM-07).

`publication.request`: only the author of the document asks for its publication (E10.2a, decision
of 22/12/2026), whatever the grant the matrix gives the role: an archivist or an administrator who
is not its author does not. The refusal is a `404`: the rule reads like a visibility rule, so a
document someone else wrote, and the request made on it, are not shown to be there (INV-5).
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, false, true

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.documents.api import DocumentTarget
from kimoko.modules.publication.domain.moderation import PlatformPublicationTarget
from kimoko.modules.publication.domain.reports import ReportTarget

__all__ = [
    "PublicationAuthorizeRule",
    "PublicationReportRule",
    "PublicationRequestRule",
    "PublicationSuspendRule",
    "PublicationWithdrawRule",
    "register_policies",
]


class PublicationRequestRule:
    @property
    def read_permission(self) -> Permission | None:
        return Permission.PUBLICATION_REQUEST

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if (
            not isinstance(resource, DocumentTarget)
            or context.kind is not ContextKind.ORGANIZATION
            or resource.organization_id != context.organization_id
            or context.user_id is None
        ):
            return False
        # `own` and `all` alike: the matrix grants the archivist `all`, the decision keeps the
        # author alone (an archivist who wrote the document is its author).
        return grant in (Grant.OWN, Grant.ALL) and resource.author_id == context.user_id

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # requests are listed through their document, in E10.2b


class PublicationAuthorizeRule:
    """`publication.authorize` (SECURITY_MODEL.md §5.3): the author of the document (`own`), the
    archivist on an institutional fonds, the administrator of the organisation (`all`). Anyone
    else gets a `404`, as for the request itself (E10.3b)."""

    @property
    def read_permission(self) -> Permission | None:
        return Permission.PUBLICATION_AUTHORIZE

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if (
            not isinstance(resource, DocumentTarget)
            or context.kind is not ContextKind.ORGANIZATION
            or resource.organization_id != context.organization_id
            or context.user_id is None
        ):
            return False
        if grant is Grant.OWN:
            return resource.author_id == context.user_id
        if grant is Grant.INSTITUTIONAL:
            return resource.is_institutional
        return grant is Grant.ALL

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # a request is reached through its document


class PublicationWithdrawRule:
    """`publication.withdraw` (DOMAIN_MODEL.md §9.15, E12.1): the author of the document (`own`),
    the archivist and the administrator of the organisation (`all`). Anyone else gets a `404`, as
    for `authorize`: the publication is reached through its document."""

    @property
    def read_permission(self) -> Permission | None:
        return Permission.PUBLICATION_WITHDRAW

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if (
            not isinstance(resource, DocumentTarget)
            or context.kind is not ContextKind.ORGANIZATION
            or resource.organization_id != context.organization_id
            or context.user_id is None
        ):
            return False
        if grant is Grant.OWN:
            return resource.author_id == context.user_id
        return grant is Grant.ALL

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # a publication is reached through its document


class PublicationSuspendRule:
    """`publication.suspend` (DOMAIN_MODEL.md §9.15, H-12, E12.1b): suspend and resume, the
    administrator of the organisation alone (`all`). Anyone else gets a `404`: the publication is
    reached through its document. The operator acts in the platform context (E13.5c, API-11,
    ADR 0095): grant `all` on a `PlatformPublicationTarget` only, which carries no content."""

    @property
    def read_permission(self) -> Permission | None:
        return Permission.PUBLICATION_SUSPEND

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if isinstance(resource, PlatformPublicationTarget):
            return context.kind is ContextKind.PLATFORM and grant is Grant.ALL
        return (
            isinstance(resource, DocumentTarget)
            and context.kind is ContextKind.ORGANIZATION
            and resource.organization_id == context.organization_id
            and context.user_id is not None
            and grant is Grant.ALL
        )

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # a publication is reached through its document


class PublicationReportRule:
    """`publication.report.handle` (H-12, E12.2b): the queue of reports of an organisation, read
    and handled by its administrator alone (`all`). Anyone else gets a `404` on a report and an
    empty list: the reports, their messages included, are not shown to be there."""

    @property
    def read_permission(self) -> Permission | None:
        return Permission.PUBLICATION_REPORT_HANDLE

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        return (
            isinstance(resource, ReportTarget)
            and context.kind is ContextKind.ORGANIZATION
            and resource.organization_id == context.organization_id
            and context.user_id is not None
            and grant is Grant.ALL
        )

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        # The statement already names the organisation of the context (and RLS, INV-5).
        return true() if Grant.ALL in grants else false()


def register_policies(registry: PolicyRegistry) -> None:
    registry.register((Permission.PUBLICATION_REQUEST,), PublicationRequestRule())
    registry.register((Permission.PUBLICATION_AUTHORIZE,), PublicationAuthorizeRule())
    registry.register((Permission.PUBLICATION_WITHDRAW,), PublicationWithdrawRule())
    registry.register((Permission.PUBLICATION_SUSPEND,), PublicationSuspendRule())
    registry.register((Permission.PUBLICATION_REPORT_HANDLE,), PublicationReportRule())
