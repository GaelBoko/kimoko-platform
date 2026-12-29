"""Supervision of the platform without content (SECURITY_MODEL.md §5.3; E13.5b, ADR 0094).

`PLATFORM_AGGREGATES` is the resource of `audit.read` (grant `aggregate`: central_supervisor)
and `platform.metrics.read` (grant `aggregate`: both platform roles): counts per organisation,
never a document, a page, a block, a file nor a text (INV-9). The window of the anomalies is
bounded: 30 days by default, one year at most.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

DEFAULT_WINDOW: Final = timedelta(days=30)
MAX_WINDOW: Final = timedelta(days=365)


@dataclass(frozen=True, slots=True)
class PlatformAggregates:
    """The aggregates of every organisation, read from the platform context only (DB-04)."""


PLATFORM_AGGREGATES: Final = PlatformAggregates()


def anomaly_window_start(since: datetime | None, now: datetime) -> datetime | None:
    """Start of the window, or None when `since` is naive, in the future or over a year old."""
    if since is None:
        return now - DEFAULT_WINDOW
    if since.tzinfo is None or since > now or since < now - MAX_WINDOW:
        return None
    return since
