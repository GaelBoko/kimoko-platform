"""Authorisation rule of module `storage`, registered with `AccessPolicy` (SECURITY_MODEL.md §6).

An upload is announced before any document is chosen, so it is checked at the level of the
organisation: whoever holds the permission of the purpose (`page.draft.write` for a block file,
`document.import`, `consent.manage`) may upload to their active organisation, whatever the grant
except `invited`: every member holds the guest role, which proves nothing before a document is
chosen, so a guest uploads once `documents` (E4) can check an actual invitation. The
document-level check happens when the file is attached to a block, import or consent (E4, E8):
a file nobody references is inert.

Module `documents` (E4) extends this rule for `page.draft.write` instead of registering another
one (a permission has one rule).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, false

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.ingestion.domain.uploads import UploadPurpose

UPLOAD_PERMISSIONS = {
    UploadPurpose.BLOCK_FILE: Permission.PAGE_DRAFT_WRITE,
    UploadPurpose.IMPORT: Permission.DOCUMENT_IMPORT,
    UploadPurpose.CONSENT_PROOF: Permission.CONSENT_MANAGE,
}


@dataclass(frozen=True, slots=True)
class UploadTarget:
    """The organisation an upload is announced into."""

    organization_id: UUID


class UploadRule:
    @property
    def read_permission(self) -> Permission | None:
        return None

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        # `invited` (guest contributor) is held by every member as a document role: it proves
        # nothing before a document is chosen. A guest uploads once `documents` (E4) can check
        # an actual invitation; until then the grant is refused, never assumed.
        return (
            grant is not Grant.INVITED
            and isinstance(resource, UploadTarget)
            and context.kind is ContextKind.ORGANIZATION
            and resource.organization_id == context.organization_id
        )

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # uploads are never listed through a permission


def register_policies(registry: PolicyRegistry) -> None:
    registry.register(UPLOAD_PERMISSIONS.values(), UploadRule())
