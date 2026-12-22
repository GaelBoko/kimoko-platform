"""Options of a publication request (E10.2a; API_SPECIFICATION.md §9.6). Pure.

What the author chooses besides the scope: the public title and description, the licence, the
terms of download (`view_only` by default, DATABASE_DESIGN §12), an expiry, and whether the pages
archived later join the publication (R15, H-03). The limits are those of a title or a note on a
public page, not of the database."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Final

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = ["DOWNLOAD_TERMS", "RequestOptions", "validate_options"]

DOWNLOAD_TERMS: Final = ("view_only", "download_allowed")
_TITLE_MAX: Final = 300
_DESCRIPTION_MAX: Final = 5000
_LICENSE_MAX: Final = 100


@dataclass(frozen=True, slots=True)
class RequestOptions:
    public_title: str
    public_description: str | None = None
    license: str | None = None
    download_terms: str = "view_only"
    expires_at: datetime | None = None
    include_future_pages: bool = True


def _blank_to_none(value: str | None) -> str | None:
    stripped = value.strip() if value is not None else None
    return stripped or None


def validate_options(options: RequestOptions, *, now: datetime) -> RequestOptions:
    """The options with their texts trimmed, or `VALIDATION_ERROR` naming each field at fault."""
    title = options.public_title.strip()
    description = _blank_to_none(options.public_description)
    licence = _blank_to_none(options.license)
    errors: list[FieldError] = []
    if not title:
        errors.append(FieldError("public_title", "REQUIRED", "required"))
    elif len(title) > _TITLE_MAX:
        errors.append(FieldError("public_title", "TOO_LONG", "too long"))
    if description is not None and len(description) > _DESCRIPTION_MAX:
        errors.append(FieldError("public_description", "TOO_LONG", "too long"))
    if licence is not None and len(licence) > _LICENSE_MAX:
        errors.append(FieldError("license", "TOO_LONG", "too long"))
    if options.download_terms not in DOWNLOAD_TERMS:
        errors.append(FieldError("download_terms", "INVALID", "invalid"))
    if options.expires_at is not None and options.expires_at <= now:
        errors.append(FieldError("expires_at", "NOT_IN_THE_FUTURE", "not in the future"))
    if errors:
        raise KimokoError(ErrorCode.VALIDATION_ERROR, field_errors=errors)
    return RequestOptions(
        public_title=title,
        public_description=description,
        license=licence,
        download_terms=options.download_terms,
        expires_at=options.expires_at,
        include_future_pages=options.include_future_pages,
    )
