"""The handling of a report (DOMAIN_MODEL.md §9.16, H-12, SEC-16; E12.2b, ADR 0086).

A visitor's report, filed for its organisation by the publisher (E12.2a), is handled once by the
administrator of the organisation: a written resolution (10 to 1000 characters) and an action on
the publication, none, suspend (moderation) or withdraw. The resolution is the reason of the
action: one text for the administrator. Pure: no I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError
from kimoko.modules.publication.domain.override import REASON_MAX_LENGTH, REASON_MIN_LENGTH
from kimoko.modules.publication.domain.publication_state import PublicationState

__all__ = ["ReportAction", "ReportReason", "ReportState", "ReportTarget", "require_resolution"]

# `app.report_reason` (DATABASE_DESIGN.md §2.2): the category the visitor chose.
ReportReason = Literal["illegal", "personal_data", "rights", "error", "other"]


def require_resolution(resolution: str) -> str:
    """The written resolution, trimmed: 10 to 1000 characters, as the reason of a withdrawal or a
    suspension it may become (`422 VALIDATION_ERROR`, field `resolution`)."""
    trimmed = resolution.strip()
    if not REASON_MIN_LENGTH <= len(trimmed) <= REASON_MAX_LENGTH:
        raise KimokoError(
            ErrorCode.VALIDATION_ERROR,
            field_errors=[FieldError("resolution", "LENGTH", "length")],
        )
    return trimmed


class ReportState(StrEnum):
    """The queue of the organisation: open (`handled_at` null) or handled."""

    OPEN = "open"
    HANDLED = "handled"


class ReportAction(StrEnum):
    NONE = "none"
    SUSPEND = "suspend"
    WITHDRAW = "withdraw"

    @property
    def target(self) -> PublicationState | None:
        """The state the publication moves to, None when the publication is left as it is."""
        if self is ReportAction.SUSPEND:
            return PublicationState.SUSPENDED
        if self is ReportAction.WITHDRAW:
            return PublicationState.WITHDRAWN
        return None


@dataclass(frozen=True, slots=True)
class ReportTarget:
    """The resource of `publication.report.handle`: the queue of an organisation."""

    organization_id: UUID
