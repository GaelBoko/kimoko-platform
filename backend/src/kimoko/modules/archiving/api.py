"""Facade of module `archiving`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E11.3b1: `to_html`, a sealed ProseMirror document as escaped HTML, for `pub.block.text_html`
(a node outside the schema raises `RenditionError`).
E10.3c2: `SealVerification.examine`, the files of a page hashed again and read, for the checks.
E5.4b: `PageSealer`, the core of the seal of a page (no endpoint yet).
E5.3: `PageArchiveService` (archiving preview and token), the renderer and validator it runs.
E13.2a: `ArchiveFixitySweep`, the integrity sweep of the archived pages on one copy (ADR 0092).
E12.4a: `register_policies`, the rules of the withdrawal of a page (H-02).
E12.4b2: `PageWithdrawn` and `read_withdrawal_notices`, for the public notice of a withdrawn page.
E12.4b3: `RecordedWithdrawals`, the port `documents` reads a withdrawn page with (quarantine).
E11.2c2: the rendition types and `page_labels`, for the partial public copy rendered again.
"""

from __future__ import annotations

from kimoko.modules.archiving.domain.rendition import (
    PageLabels,
    RenditionBlock,
    RenditionError,
    RenditionFile,
    RenditionPage,
)
from kimoko.modules.archiving.domain.richtext_html import to_html
from kimoko.modules.archiving.events import PageArchived, PageWithdrawn
from kimoko.modules.archiving.policies import register_policies
from kimoko.modules.archiving.providers.verapdf_validator import VeraPdfValidator
from kimoko.modules.archiving.providers.weasyprint_renderer import WeasyPrintRenderer
from kimoko.modules.archiving.services.fixity_sweep import ArchiveFixitySweep, SweepReport
from kimoko.modules.archiving.services.labels import page_labels
from kimoko.modules.archiving.services.preview import PageArchiveService
from kimoko.modules.archiving.services.quarantine import RecordedWithdrawals
from kimoko.modules.archiving.services.sealing import PageSealer, SealedPage
from kimoko.modules.archiving.services.seals import RecordedSeals
from kimoko.modules.archiving.services.verification import (
    ExaminedFile,
    ExaminedPage,
    SealVerification,
)
from kimoko.modules.archiving.services.withdrawal_notices import read_withdrawal_notices

__all__ = [
    "ArchiveFixitySweep",
    "ExaminedFile",
    "ExaminedPage",
    "PageArchiveService",
    "PageArchived",
    "PageLabels",
    "PageSealer",
    "PageWithdrawn",
    "RecordedSeals",
    "RecordedWithdrawals",
    "RenditionBlock",
    "RenditionError",
    "RenditionFile",
    "RenditionPage",
    "SealVerification",
    "SealedPage",
    "SweepReport",
    "VeraPdfValidator",
    "WeasyPrintRenderer",
    "page_labels",
    "read_withdrawal_notices",
    "register_policies",
    "to_html",
]
