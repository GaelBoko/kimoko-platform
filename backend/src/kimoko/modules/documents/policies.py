"""Authorisation rule of module `documents` (SECURITY_MODEL.md §5.4, §6; DOM-04, DOM-12, H-21).

One rule for `document.read` and `document.update` (their grants never overlap: read has
`invited`, `own_or_org_archived` and `all`, update has `own` and `institutional`). Transverse
rules applied even to `all` (§5.4): a document that holds no archived page yet is in construction
and is visible to its author and to its active guests only (R1, DOM-12) — never to another
author, an archivist or an administrator; once a page is archived, `all` (archivist,
administrator) reads it whatever its visibility, an author reads it when it is `org` (H-21),
`restricted` stays with its author, guests, archivists and administrators (SEC-02).

`predicate` is the same decision as a SQL condition: it joins the query before sort, cursor and
count (INV-4). `allows` is the decision for a loaded `DocumentTarget`.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, and_, exists, false, or_

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.documents.repositories.tables import document, document_member

READ_PERMISSIONS = (Permission.DOCUMENT_READ, Permission.DOCUMENT_UPDATE)
_ARCHIVED_STATES = ("archived", "sealed")


@dataclass(frozen=True, slots=True)
class DocumentTarget:
    organization_id: UUID
    author_id: UUID
    is_institutional: bool
    internal_visibility: str
    state: str
    guest_ids: frozenset[UUID]  # active guest contributors (`document_member`, H-08)

    @property
    def has_archived_page(self) -> bool:
        return self.state in _ARCHIVED_STATES


class DocumentRule:
    @property
    def read_permission(self) -> Permission | None:
        return Permission.DOCUMENT_READ

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if (
            not isinstance(resource, DocumentTarget)
            or context.kind is not ContextKind.ORGANIZATION
            or resource.organization_id != context.organization_id
            or context.user_id is None
        ):
            return False
        user = context.user_id
        is_author = resource.author_id == user
        match grant:
            case Grant.OWN:
                return is_author
            case Grant.INSTITUTIONAL:
                return resource.is_institutional
            case Grant.INVITED:
                return user in resource.guest_ids
            case Grant.OWN_OR_ORG_ARCHIVED:
                return is_author or (
                    resource.has_archived_page and resource.internal_visibility == "org"
                )
            case Grant.ALL:
                return is_author or user in resource.guest_ids or resource.has_archived_page
            case _:
                return False

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        if context.kind is not ContextKind.ORGANIZATION or context.user_id is None:
            return false()
        user = context.user_id
        archived = document.c.state.in_(_ARCHIVED_STATES)
        clauses: list[ColumnElement[bool]] = []
        if grants & {Grant.OWN, Grant.OWN_OR_ORG_ARCHIVED, Grant.ALL}:
            clauses.append(document.c.author_id == user)
        if Grant.INVITED in grants or Grant.ALL in grants:
            clauses.append(
                exists().where(
                    and_(
                        document_member.c.document_id == document.c.id,
                        document_member.c.organization_id == document.c.organization_id,
                        document_member.c.user_id == user,
                        document_member.c.revoked_at.is_(None),
                    )
                )
            )
        if Grant.OWN_OR_ORG_ARCHIVED in grants:
            clauses.append(and_(archived, document.c.internal_visibility == "org"))
        if Grant.ALL in grants:
            clauses.append(archived)
        if Grant.INSTITUTIONAL in grants:
            clauses.append(document.c.is_institutional.is_(True))
        if not clauses:
            return false()
        return and_(document.c.organization_id == context.organization_id, or_(*clauses))


def register_policies(registry: PolicyRegistry) -> None:
    registry.register(READ_PERMISSIONS, DocumentRule())
