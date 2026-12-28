"""Authorisation rules of module `archiving` (SECURITY_MODEL.md §5.3; H-02; E12.4a, ADR 0088).

- `page.withdraw.request`: the author of the document (`own`), the archivist and the
  administrator of the organisation (`all`). A refusal is a `404`, as for `publication.withdraw`:
  the request is reached through a page the caller already reads.
- `page.withdraw.approve`: the archivist and the administrator (`all`), on a request of their
  organisation. Which seat a person fills is the service's to decide (DOM-14, decision B).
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
    "PageWithdrawApproveRule",
    "PageWithdrawRequestRule",
    "WithdrawalTarget",
    "register_policies",
]


@dataclass(frozen=True, slots=True)
class WithdrawalTarget:
    """The withdrawal requests of an organisation, for `page.withdraw.approve`."""

    organization_id: UUID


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


def register_policies(registry: PolicyRegistry) -> None:
    registry.register((Permission.PAGE_WITHDRAW_REQUEST,), PageWithdrawRequestRule())
    registry.register((Permission.PAGE_WITHDRAW_APPROVE,), PageWithdrawApproveRule())
