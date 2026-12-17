"""What may be removed from `working`, and after how long (ADR 0038). Pure."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Final

from kimoko.modules.storage.domain.keys import FileRole

__all__ = ["MAX_PURGED", "PURGE_AFTER"]

# A role that is not listed is never purged (imports and their originals wait for E6).
PURGE_AFTER: Final[Mapping[FileRole, timedelta]] = {
    FileRole.ARCHIVAL_RENDITION: timedelta(hours=24),  # a preview; its token lives 15 minutes
    FileRole.BLOCK_FILE: timedelta(days=7),
    FileRole.CONSENT_PROOF: timedelta(days=7),
}
MAX_PURGED: Final = 500  # per run; the rest waits for the next one
