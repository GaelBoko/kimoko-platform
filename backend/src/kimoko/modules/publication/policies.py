"""Authorisation rule of module `publication` (SECURITY_MODEL.md §5.3; DOMAIN_MODEL.md DOM-07).

`publication.request`: only the author of the document asks for its publication (E10.2a, decision
of 22/12/2026), whatever the grant the matrix gives the role: an archivist or an administrator who
is not its author does not. The refusal is a `404`: the rule reads like a visibility rule, so a
document someone else wrote, and the request made on it, are not shown to be there (INV-5).
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, false

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.documents.api import DocumentTarget

__all__ = ["PublicationRequestRule", "register_policies"]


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


def register_policies(registry: PolicyRegistry) -> None:
    registry.register((Permission.PUBLICATION_REQUEST,), PublicationRequestRule())
