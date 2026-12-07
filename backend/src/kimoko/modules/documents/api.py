"""Facade of module `documents`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E4.2: documents in construction (create, list, read, update), their rights rule and the
`DocumentTarget` the other modules of E4 build their own checks on.
E4.3: pages in construction, and `DraftUploadTarget` / `has_invitation` for the upload of a block
file (`ingestion`).
"""

from __future__ import annotations

from kimoko.modules.documents.policies import (
    DocumentTarget,
    DraftUploadTarget,
    register_policies,
)
from kimoko.modules.documents.repositories.documents import has_invitation
from kimoko.modules.documents.services.documents import (
    DocumentDetail,
    DocumentPage,
    DocumentService,
    DocumentView,
)
from kimoko.modules.documents.services.pages import PageListing, PageService, PageView

__all__ = [
    "DocumentDetail",
    "DocumentPage",
    "DocumentService",
    "DocumentTarget",
    "DocumentView",
    "DraftUploadTarget",
    "PageListing",
    "PageService",
    "PageView",
    "has_invitation",
    "register_policies",
]
