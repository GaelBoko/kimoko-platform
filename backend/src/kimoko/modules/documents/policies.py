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

`page.draft.write` (E4.3): the author, the active guests (DOM-05), archivists and administrators on
an institutional holding (DOM-04). Reading a draft is `draft_visibility`: author and active guests
(R1), plus, on an institutional holding, the archivist or administrator who created that draft, who
never sees the drafts of others (DOM-12, H-33, ADR 0023).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, FromClause, and_, exists, false, or_

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.documents.domain.documents import INSTITUTIONAL_ROLES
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


@dataclass(frozen=True, slots=True)
class DraftUploadTarget:
    """A file for a block, announced before its document is chosen (E3.3): checked at the level
    of the organisation; a guest needs an actual invitation to one of its documents."""

    organization_id: UUID
    has_invitation: bool


@dataclass(frozen=True, slots=True)
class SourceTarget:
    """A source created on its own, tied to no document yet: like `DraftUploadTarget`."""

    organization_id: UUID
    has_invitation: bool


@dataclass(frozen=True, slots=True)
class ConsentUploadTarget:
    """A proof of consent, uploaded before the consent that cites it."""

    organization_id: UUID


@dataclass(frozen=True, slots=True)
class ImportTarget:
    """A file imported to become pages, checked at the level of the organisation
    (`document.import`); an import into an existing document adds the document-level check."""

    organization_id: UUID


def _active_guest(user: UUID) -> ColumnElement[bool]:
    return (
        exists()
        .where(
            and_(
                document_member.c.document_id == document.c.id,
                document_member.c.organization_id == document.c.organization_id,
                document_member.c.user_id == user,
                document_member.c.revoked_at.is_(None),
            )
        )
        .correlate(document)
    )


def draft_visibility(context: TenantContext, drafts: FromClause) -> ColumnElement[bool]:
    """Which rows of `drafts` (`app.page` or an alias), joined to `document`, the context sees."""
    user = context.user_id
    if context.kind is not ContextKind.ORGANIZATION or user is None:
        return false()
    clauses: list[ColumnElement[bool]] = [document.c.author_id == user, _active_guest(user)]
    if context.roles & INSTITUTIONAL_ROLES:
        clauses.append(and_(document.c.is_institutional.is_(True), drafts.c.created_by == user))
    return or_(*clauses)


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
            clauses.append(_active_guest(user))
        if Grant.OWN_OR_ORG_ARCHIVED in grants:
            clauses.append(and_(archived, document.c.internal_visibility == "org"))
        if Grant.ALL in grants:
            clauses.append(archived)
        if Grant.INSTITUTIONAL in grants:
            clauses.append(document.c.is_institutional.is_(True))
        if not clauses:
            return false()
        return and_(document.c.organization_id == context.organization_id, or_(*clauses))


class PageDraftRule:
    """No `read_permission`: services check `document.read` and `draft_visibility` first (404),
    then this rule (403)."""

    @property
    def read_permission(self) -> Permission | None:
        return None

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if (
            not isinstance(resource, (DocumentTarget, DraftUploadTarget))
            or context.kind is not ContextKind.ORGANIZATION
            or resource.organization_id != context.organization_id
            or context.user_id is None
        ):
            return False
        if isinstance(resource, DraftUploadTarget):
            if grant is Grant.INVITED:
                return resource.has_invitation
            return grant in (Grant.OWN, Grant.INSTITUTIONAL)
        match grant:
            case Grant.OWN:
                return resource.author_id == context.user_id
            case Grant.INVITED:
                return context.user_id in resource.guest_ids
            case Grant.INSTITUTIONAL:
                return resource.is_institutional
            case _:
                return False

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # drafts are never listed through the write permission


class SourceRule:
    """`source.create`: on a document when the source is cited from one of its blocks, else on
    the organisation (`SourceTarget`)."""

    @property
    def read_permission(self) -> Permission | None:
        return None

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if (
            not isinstance(resource, (DocumentTarget, SourceTarget))
            or context.kind is not ContextKind.ORGANIZATION
            or resource.organization_id != context.organization_id
            or context.user_id is None
        ):
            return False
        match grant:
            case Grant.ALL:
                return True
            case Grant.OWN:
                return isinstance(resource, SourceTarget) or resource.author_id == context.user_id
            case Grant.INVITED:
                if isinstance(resource, SourceTarget):
                    return resource.has_invitation
                return context.user_id in resource.guest_ids
            case _:
                return False

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # sources are listed through the blocks that cite them


class TrustRule:
    """`trust.change`: the author on their documents, the archivist on any content they read.
    Which transition of validation each may take is data (`validation_transition_rule`)."""

    @property
    def read_permission(self) -> Permission | None:
        return None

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
        return false()


class ConsentRule:
    """`consent.manage`: the author on their documents, archivists and administrators on any
    page they read."""

    @property
    def read_permission(self) -> Permission | None:
        return None

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if (
            not isinstance(resource, (DocumentTarget, ConsentUploadTarget))
            or context.kind is not ContextKind.ORGANIZATION
            or resource.organization_id != context.organization_id
            or context.user_id is None
        ):
            return False
        if grant is Grant.OWN:
            return (
                isinstance(resource, ConsentUploadTarget) or resource.author_id == context.user_id
            )
        return grant is Grant.ALL

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()


class InviteRule:
    """`document.invite`: the author on their documents, an administrator on any document they
    read (a document in construction is not one: DOM-12)."""

    @property
    def read_permission(self) -> Permission | None:
        return None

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
        return false()


def register_policies(registry: PolicyRegistry) -> None:
    registry.register(READ_PERMISSIONS, DocumentRule())
    registry.register((Permission.DOCUMENT_SEAL,), DocumentRule())  # E8.1: own / institutional
    registry.register((Permission.SEARCH_PRIVATE,), DocumentRule())  # E9.1: same rows as read
    registry.register((Permission.PAGE_DRAFT_WRITE,), PageDraftRule())
    # page.archive (E5.3): own / institutional, the same decision on a `DocumentTarget`.
    registry.register((Permission.PAGE_ARCHIVE,), PageDraftRule())
    registry.register((Permission.SOURCE_CREATE,), SourceRule())
    registry.register((Permission.TRUST_CHANGE,), TrustRule())
    registry.register((Permission.CONSENT_MANAGE,), ConsentRule())
    registry.register((Permission.DOCUMENT_INVITE,), InviteRule())
