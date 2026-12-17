"""Facade of module `archiving`: the only entry point for other modules (ARCHITECTURE.md §6.3).

E5.4b: `PageSealer`, the core of the seal of a page (no endpoint yet).
E5.3: `PageArchiveService` (archiving preview and token), the renderer and validator it runs.
"""

from __future__ import annotations

from kimoko.modules.archiving.providers.verapdf_validator import VeraPdfValidator
from kimoko.modules.archiving.providers.weasyprint_renderer import WeasyPrintRenderer
from kimoko.modules.archiving.services.preview import PageArchiveService
from kimoko.modules.archiving.services.sealing import PageSealer, SealedPage
from kimoko.modules.archiving.services.seals import RecordedSeals

__all__ = [
    "PageArchiveService",
    "PageSealer",
    "RecordedSeals",
    "SealedPage",
    "VeraPdfValidator",
    "WeasyPrintRenderer",
]
