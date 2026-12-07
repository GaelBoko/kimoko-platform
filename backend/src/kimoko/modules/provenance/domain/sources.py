"""Sources (DOMAIN_MODEL.md §8.1). Pure: no I/O.

A source is proposed with a type of the closed list (data: `app.source_type`), confirmed later by
an archivist. Its URL is stored, never fetched by the server (SEC-12).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

SOURCE_TYPE_CODES = (
    "peer_reviewed",
    "institutional",
    "book",
    "technical_report",
    "testimony",
    "oral_source",
    "personal_document",
)
MAX_REFERENCE = 4000
MAX_URL = 2000
MAX_LOCATOR = 500
MAX_CSL_BYTES = 16 * 1024
MAX_SOURCES_PER_BLOCK = 50


@dataclass(frozen=True, slots=True)
class NewSource:
    source_type: str
    reference_text: str
    url: str | None = None
    csl_json: dict[str, Any] | None = None
    archived_page_id: UUID | None = None
    author_identified: bool | None = None
    date_known: bool | None = None


def invalid_field(field: str, code: str = "INVALID") -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError(field, code, "invalid")]
    )


def check_source_type(code: str) -> None:
    if code not in SOURCE_TYPE_CODES:
        raise invalid_field("source_type")


def validate_source(source: NewSource) -> None:
    check_source_type(source.source_type)
    if not source.reference_text.strip() or len(source.reference_text) > MAX_REFERENCE:
        raise invalid_field("reference_text")
    if source.url is not None and not _web_url(source.url):
        raise invalid_field("url")
    csl = source.csl_json
    if csl is not None and len(json.dumps(csl).encode()) > MAX_CSL_BYTES:
        raise invalid_field("csl_json", "TOO_LONG")


def validate_locator(locator: str | None) -> None:
    if locator is not None and len(locator) > MAX_LOCATOR:
        raise invalid_field("locator", "TOO_LONG")


def _web_url(url: str) -> bool:
    """`http(s)` with a host, without spaces or control characters (also `ck_source_url`)."""
    if len(url) > MAX_URL or not url.isprintable() or " " in url:
        return False
    if not url.startswith(("http://", "https://")):
        return False
    try:
        return bool(urlsplit(url).hostname)
    except ValueError:  # e.g. a malformed IPv6 host
        return False
