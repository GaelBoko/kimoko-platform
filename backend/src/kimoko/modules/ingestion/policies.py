"""Rights of an upload, checked with `AccessPolicy` (SECURITY_MODEL.md §6).

An upload is announced before any document is chosen, so it is checked at the level of the
organisation: whoever holds the permission of the purpose (`page.draft.write` for a block file,
`document.import`, `consent.manage`) may upload to their active organisation. The document-level
check happens when the file is attached to a block, import or consent (E4, E8): a file nobody
references is inert.

A permission has one rule: `page.draft.write` and `consent.manage` belong to `documents` (its
`DraftUploadTarget`, a guest needing an actual invitation, and `ConsentUploadTarget`); this module
registers `document.import` and refuses `invited`. The import itself (`archiving`, E7.3a) checks
the same permission with the `ImportTarget` of `documents`: one rule, two callers.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, false

from kimoko.core.security.access import PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.documents.api import ImportTarget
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
        # `invited` is held by every member as a document role: it proves nothing here.
        return (
            grant is not Grant.INVITED
            and isinstance(resource, UploadTarget | ImportTarget)
            and context.kind is ContextKind.ORGANIZATION
            and resource.organization_id == context.organization_id
        )

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        return false()  # uploads are never listed through a permission


def register_policies(registry: PolicyRegistry) -> None:
    registry.register((Permission.DOCUMENT_IMPORT,), UploadRule())
