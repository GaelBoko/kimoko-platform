"""Which objects of the archive may be purged (ARCHITECTURE.md §13.4; INV-1, ADR 0028, 0037).

Pure: no I/O. An orphan was written by an archiving whose transaction then failed. A mistake here
destroys a sealed page, so anything not recognised for certain is kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from kimoko.modules.storage.domain.keys import FileRole

__all__ = ["MAX_ORPHANS", "MIN_AGE", "ArchiveVersion", "TooManyOrphansError", "owner_of"]

MIN_AGE: Final = timedelta(hours=24)  # no archiving transaction lives that long
# More than this in one run is not the debris of failed transactions: typically a database
# restored from an older backup, which no longer knows pages that are sealed (ADR 0037).
MAX_ORPHANS: Final = 100

_UUID: Final = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_ROLES: Final = "|".join(role.value for role in FileRole)
# `{org}/{document}/{page}/{role}/{sha256}.{ext}`, the only shape the archiving writes.
_ARCHIVE_KEY: Final = re.compile(
    rf"(?P<org>{_UUID})/{_UUID}/(?P<page>{_UUID})/(?:{_ROLES})/[0-9a-f]{{64}}\.[a-z0-9]{{1,10}}"
)


@dataclass(frozen=True, slots=True)
class ArchiveVersion:
    """One version of an object of the archive bucket."""

    key: str
    version_id: str
    written_at: datetime


class TooManyOrphansError(RuntimeError):
    """The run found more orphans than can be explained: nothing was deleted."""


def owner_of(key: str) -> tuple[UUID, UUID] | None:
    """(organisation, page) named by an archive key, `None` for any other key."""
    found = _ARCHIVE_KEY.fullmatch(key)
    return None if found is None else (UUID(found["org"]), UUID(found["page"]))
