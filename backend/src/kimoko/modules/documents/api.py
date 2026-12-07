"""Facade of module `documents`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E4.2: documents in construction (create, list, read, update), their rights rule and the
`DocumentTarget` the other modules of E4 build their own checks on.
"""

from __future__ import annotations

from kimoko.modules.documents.policies import DocumentTarget, register_policies
from kimoko.modules.documents.services.documents import (
    DocumentDetail,
    DocumentPage,
    DocumentService,
    DocumentView,
)

__all__ = [
    "DocumentDetail",
    "DocumentPage",
    "DocumentService",
    "DocumentTarget",
    "DocumentView",
    "register_policies",
]
