"""Limits of a document export, organisation settings (C9, ADR 0093, DOMAIN_MODEL.md §14; pure)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Final

__all__ = ["MAX_BYTES_SETTING", "TIMEOUT_SETTING", "TTL_SETTING", "ExportLimits"]

TTL_SETTING: Final = "export.ttl_days"
MAX_BYTES_SETTING: Final = "export.max_bytes"
TIMEOUT_SETTING: Final = "export.request_timeout_hours"
_DEFAULT_TTL_DAYS: Final = 7
_MAX_TTL_DAYS: Final = 30
_DEFAULT_TIMEOUT_HOURS: Final = 24  # hypothesis of ADR 0093 §13
_MAX_TIMEOUT_HOURS: Final = 168
_MAX_BYTES: Final = 5 * 1024**3  # the default is also the ceiling


def _bounded(value: object, ceiling: int, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= ceiling:
        return default
    return value


@dataclass(frozen=True, slots=True)
class ExportLimits:
    ttl: timedelta
    max_bytes: int  # of the exported files in clear
    # A request that is still waiting after this is given up (`failed`).
    request_timeout: timedelta = timedelta(hours=_DEFAULT_TIMEOUT_HOURS)

    @classmethod
    def from_settings(cls, settings: Mapping[str, object]) -> ExportLimits:
        """The defaults when a value is absent, malformed or out of range."""
        days = _bounded(settings.get(TTL_SETTING), _MAX_TTL_DAYS, _DEFAULT_TTL_DAYS)
        hours = _bounded(settings.get(TIMEOUT_SETTING), _MAX_TIMEOUT_HOURS, _DEFAULT_TIMEOUT_HOURS)
        return cls(
            timedelta(days=days),
            _bounded(settings.get(MAX_BYTES_SETTING), _MAX_BYTES, _MAX_BYTES),
            timedelta(hours=hours),
        )
