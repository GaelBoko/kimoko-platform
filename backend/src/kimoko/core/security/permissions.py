"""Permissions and the phase 1 matrix (SECURITY_MODEL.md §5.1 to §5.3), as data.

`PERMISSION_MATRIX[permission][role]` is the scope qualifier (`Grant`) of a cell; an absent role
is a refusal (`—`). The matrix is checked cell by cell against the table of SECURITY_MODEL.md
§5.3 by `tests/unit/core/test_permission_matrix.py`: change both in the same PR.

A qualified grant (`own`, `invited`, `institutional`...) only means something for a resource; the
module that owns the resource decides it in its `policies.py` (`core.security.access`).
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final


class Permission(StrEnum):
    PUBLIC_READ = "public.read"
    DOCUMENT_CREATE = "document.create"
    DOCUMENT_READ = "document.read"
    DOCUMENT_UPDATE = "document.update"
    PAGE_DRAFT_WRITE = "page.draft.write"
    PAGE_ARCHIVE = "page.archive"
    DOCUMENT_SEAL = "document.seal"
    DOCUMENT_IMPORT = "document.import"
    DOCUMENT_INVITE = "document.invite"
    DOCUMENT_EXPORT = "document.export"
    FILE_ORIGINAL_READ = "file.original.read"
    SOURCE_CREATE = "source.create"
    SOURCE_TYPE_CONFIRM = "source.type.confirm"
    TRUST_CHANGE = "trust.change"
    CONSENT_MANAGE = "consent.manage"
    PUBLICATION_REQUEST = "publication.request"
    PUBLICATION_AUTHORIZE = "publication.authorize"
    PUBLICATION_WITHDRAW = "publication.withdraw"
    PUBLICATION_SUSPEND = "publication.suspend"
    PUBLICATION_REPORT_HANDLE = "publication.report.handle"
    PAGE_WITHDRAW_REQUEST = "page.withdraw.request"
    PAGE_WITHDRAW_APPROVE = "page.withdraw.approve"
    PAGE_QUARANTINE_READ = "page.quarantine.read"
    SEARCH_PRIVATE = "search.private"
    AUDIT_READ = "audit.read"
    AUDIT_VERIFY = "audit.verify"
    FIXITY_READ = "fixity.read"
    ORG_MEMBERS_MANAGE = "org.members.manage"
    ORG_SETTINGS_MANAGE = "org.settings.manage"
    POLICY_MANAGE = "policy.manage"
    QUALITY_MANAGE = "quality.manage"
    PROCESSING_REGISTER_MANAGE = "processing_register.manage"
    PLATFORM_ORGANIZATIONS_MANAGE = "platform.organizations.manage"
    PLATFORM_METRICS_READ = "platform.metrics.read"


class Grant(StrEnum):
    """Scope qualifiers of SECURITY_MODEL.md §5.2."""

    ALL = "all"  # ✔: any resource of the active context, subject to the rules of §5.4
    OWN = "own"  # documents whose author is the user
    INVITED = "invited"  # documents where the user is an active guest contributor (H-08)
    INSTITUTIONAL = "institutional"  # institutional holdings (`document.is_institutional`)
    OWN_OR_ORG_ARCHIVED = "own_or_org_archived"  # own + archived pages of the org (H-21, R1)
    AGGREGATE = "aggregate"  # aggregates without content only
    REQUEST_APPROVER = "request_approver"  # the two approvers of a withdrawal request (H-02)
    PLATFORM_CHAIN = "platform_chain"  # the technical audit chain `platform` only


class RoleScope(StrEnum):
    ORGANIZATION = "organization"
    DOCUMENT = "document"
    PLATFORM = "platform"


# SECURITY_MODEL.md §5.1 (phase 1 roles; `validator` arrives in phase 2 with its column).
ROLE_SCOPES: Final[Mapping[str, RoleScope]] = MappingProxyType(
    {
        "visitor": RoleScope.ORGANIZATION,
        "guest_contributor": RoleScope.DOCUMENT,  # held through `document_member` (H-08)
        "author": RoleScope.ORGANIZATION,
        "archivist": RoleScope.ORGANIZATION,
        "org_admin": RoleScope.ORGANIZATION,
        "central_supervisor": RoleScope.PLATFORM,
        "platform_operator": RoleScope.PLATFORM,
    }
)
# Column order of the table of §5.3.
MATRIX_ROLES: Final = (
    "visitor",
    "guest_contributor",
    "author",
    "archivist",
    "org_admin",
    "central_supervisor",
    "platform_operator",
)

_N: None = None
_A = Grant.ALL
_OWN = Grant.OWN
_INV = Grant.INVITED
_INST = Grant.INSTITUTIONAL
_OOA = Grant.OWN_OR_ORG_ARCHIVED
_AGG = Grant.AGGREGATE
_APPR = Grant.REQUEST_APPROVER
_PCH = Grant.PLATFORM_CHAIN

_P = Permission
# Columns: visitor, guest_contributor, author, archivist, org_admin, central_supervisor,
# platform_operator. Notes on cells:
# - `page.withdraw.approve`: one approval per seat (archivist, admin), checked by H-02's service;
# - `policy.manage`: organisation settings for org_admin (API-12), global rules for the
#   supervisor; `publication.suspend` of the operator: platform-wide (H-12). A platform role is
#   only ever held in the platform context, so its ✔ applies there.
_ROWS: Final[dict[Permission, tuple[Grant | None, ...]]] = {
    _P.PUBLIC_READ: (_A, _A, _A, _A, _A, _A, _A),
    _P.DOCUMENT_CREATE: (_N, _N, _A, _A, _A, _N, _N),
    _P.DOCUMENT_READ: (_N, _INV, _OOA, _A, _A, _N, _N),
    _P.DOCUMENT_UPDATE: (_N, _N, _OWN, _N, _INST, _N, _N),
    _P.PAGE_DRAFT_WRITE: (_N, _INV, _OWN, _INST, _INST, _N, _N),
    _P.PAGE_ARCHIVE: (_N, _N, _OWN, _INST, _INST, _N, _N),
    _P.DOCUMENT_SEAL: (_N, _N, _OWN, _N, _INST, _N, _N),
    _P.DOCUMENT_IMPORT: (_N, _N, _A, _A, _N, _N, _N),
    _P.DOCUMENT_INVITE: (_N, _N, _OWN, _N, _A, _N, _N),
    _P.DOCUMENT_EXPORT: (_N, _N, _OWN, _A, _N, _N, _N),
    _P.FILE_ORIGINAL_READ: (_N, _INV, _OOA, _A, _A, _N, _N),
    _P.SOURCE_CREATE: (_N, _INV, _OWN, _A, _N, _N, _N),
    _P.SOURCE_TYPE_CONFIRM: (_N, _N, _N, _A, _N, _N, _N),
    _P.TRUST_CHANGE: (_N, _N, _OWN, _A, _N, _N, _N),
    _P.CONSENT_MANAGE: (_N, _N, _OWN, _A, _A, _N, _N),
    _P.PUBLICATION_REQUEST: (_N, _N, _OWN, _A, _N, _N, _N),
    _P.PUBLICATION_AUTHORIZE: (_N, _N, _OWN, _INST, _A, _N, _N),
    _P.PUBLICATION_WITHDRAW: (_N, _N, _OWN, _A, _A, _N, _N),
    _P.PUBLICATION_SUSPEND: (_N, _N, _N, _N, _A, _N, _A),
    _P.PUBLICATION_REPORT_HANDLE: (_N, _N, _N, _N, _A, _N, _N),
    _P.PAGE_WITHDRAW_REQUEST: (_N, _N, _OWN, _A, _A, _N, _N),
    _P.PAGE_WITHDRAW_APPROVE: (_N, _N, _N, _A, _A, _N, _N),
    _P.PAGE_QUARANTINE_READ: (_N, _N, _N, _APPR, _APPR, _N, _N),
    _P.SEARCH_PRIVATE: (_N, _INV, _OOA, _A, _A, _N, _N),
    _P.AUDIT_READ: (_N, _N, _OWN, _A, _A, _AGG, _PCH),
    _P.AUDIT_VERIFY: (_N, _N, _N, _N, _A, _N, _PCH),
    _P.FIXITY_READ: (_N, _N, _N, _A, _A, _N, _N),
    _P.ORG_MEMBERS_MANAGE: (_N, _N, _N, _N, _A, _N, _N),
    _P.ORG_SETTINGS_MANAGE: (_N, _N, _N, _N, _A, _N, _N),
    _P.POLICY_MANAGE: (_N, _N, _N, _N, _A, _A, _N),
    _P.QUALITY_MANAGE: (_N, _N, _N, _A, _N, _N, _N),
    _P.PROCESSING_REGISTER_MANAGE: (_N, _N, _N, _N, _A, _N, _N),
    _P.PLATFORM_ORGANIZATIONS_MANAGE: (_N, _N, _N, _N, _N, _N, _A),
    _P.PLATFORM_METRICS_READ: (_N, _N, _N, _N, _N, _AGG, _AGG),
}

PERMISSION_MATRIX: Final[Mapping[Permission, Mapping[str, Grant]]] = MappingProxyType(
    {
        permission: MappingProxyType(
            {role: grant for role, grant in zip(MATRIX_ROLES, row, strict=True) if grant}
        )
        for permission, row in _ROWS.items()
    }
)

# SECURITY_MODEL.md §6.3: system actors never have "all rights"; each permission is listed here
# by the epic that needs it (publisher E11, ingest E6). Empty in E1.
SYSTEM_ACTOR_GRANTS: Final[Mapping[str, Mapping[Permission, Grant]]] = MappingProxyType({})
