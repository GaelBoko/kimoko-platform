"""Authorisation rules of module `archiving` (SECURITY_MODEL.md §5.3; H-02; E12.4a, ADR 0088).

- `page.withdraw.request`: the author of the document (`own`), the archivist and the
  administrator of the organisation (`all`). A refusal is a `404`, as for `publication.withdraw`:
  the request is reached through a page the caller already reads.
- `page.withdraw.approve`: the archivist and the administrator (`all`), on a request of their
  organisation. Which seat a person fills is the service's to decide (DOM-14, decision B).
- `page.quarantine.read` (E12.4b3): the two people who approved the withdrawal of the page
  (`request_approver`), while they hold the archivist or administrator role; nobody else.
- `document.export` (E13.4b, ADR 0093): the author (`own`) and the archivist (`all`), on a document
  the caller already reads (`documents` answered `404` otherwise).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, false, true

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.documents.api import DocumentTarget

__all__ = [
    "DocumentExportRule",
    "PageQuarantineReadRule",
    "PageWithdrawApproveRule",
    "PageWithdrawRequestRule",
    "QuarantineTarget",
    "WithdrawalTarget",
    "register_policies",
]


@dataclass(frozen=True, slots=True)
class WithdrawalTarget:
    """The withdrawal requests of an organisation, for `page.withdraw.approve`."""

    organization_id: UUID


@dataclass(frozen=True, slots=True)
class QuarantineTarget:
    """A withdrawn page, for `page.quarantine.read`: the approvers of its request."""

    organization_id: UUID
    approver_ids: frozenset[UUID]


def _member_of(context: TenantContext, organization_id: UUID) -> bool:
    return (
        context.kind is ContextKind.ORGANIZATION
        and context.organization_id == organization_id
        and context.user_id is not None
    )


class PageWithdrawRequestRule:
    @property
    def read_permission(self) -> Permission | None:
        return Permission.PAGE_WITHDRAW_REQUEST

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if not isinstance(resource, DocumentTarget) or not _member_of(
            context, resource.organization_id
        ):
            return False
        if grant is Grant.OWN:
            return resource.author_id == context.user_id
        return grant is Grant.ALL

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # a request is reached through its page


class PageWithdrawApproveRule:
    @property
    def read_permission(self) -> Permission | None:
        return None  # the request is read by its approvers and its requester (service)

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        return (
            isinstance(resource, WithdrawalTarget)
            and _member_of(context, resource.organization_id)
            and grant is Grant.ALL
        )

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return true() if Grant.ALL in grants else false()


class PageQuarantineReadRule:
    @property
    def read_permission(self) -> Permission | None:
        return None  # decided page by page, never as a filter of a listing

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        return (
            isinstance(resource, QuarantineTarget)
            and _member_of(context, resource.organization_id)
            and grant is Grant.REQUEST_APPROVER
            and context.user_id in resource.approver_ids
        )

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # a withdrawn page is never listed for its content (H-02)


class DocumentExportRule:
    @property
    def read_permission(self) -> Permission | None:
        return None  # the document was read with the rights of the caller first

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        if not isinstance(resource, DocumentTarget) or not _member_of(
            context, resource.organization_id
        ):
            return False
        if grant is Grant.OWN:
            return resource.author_id == context.user_id
        return grant is Grant.ALL

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # an export is read by its requester, never listed by this right


def register_policies(registry: PolicyRegistry) -> None:
    registry.register((Permission.PAGE_WITHDRAW_REQUEST,), PageWithdrawRequestRule())
    registry.register((Permission.PAGE_WITHDRAW_APPROVE,), PageWithdrawApproveRule())
    registry.register((Permission.PAGE_QUARANTINE_READ,), PageQuarantineReadRule())
    registry.register((Permission.DOCUMENT_EXPORT,), DocumentExportRule())
