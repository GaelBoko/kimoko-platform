"""Rules of a document (DOMAIN_MODEL.md §5, DOM-01, DOM-02; pure: no I/O).

A document is created `in_construction` by an author, with a stable slug (frozen once a page is
archived: the database refuses, `slug_frozen`). The slug is the readable part of the public
identifier (H-18): lowercase letters, digits and hyphens, 2 to 96 characters.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Final

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = [
    "INSTITUTIONAL_ROLES",
    "MAX_TITLE",
    "VISIBILITIES",
    "bulk_archive_allowed",
    "slug_candidates",
    "slugify",
    "validate_fields",
    "validate_slug",
]

MAX_TITLE: Final = 500
VISIBILITIES: Final = frozenset({"org", "restricted"})  # H-21
# Roles that may open or edit an institutional holding (DOM-04, §1.3 of CLAUDE.md).
INSTITUTIONAL_ROLES: Final = frozenset({"archivist", "org_admin"})
_SLUG: Final = re.compile(r"^[a-z0-9-]{2,96}$")
_LANGUAGE: Final = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")  # BCP 47, H-16
_MAX_TEXT: Final = 4000
_BULK_SETTING: Final = "archiving.allow_bulk_archive"


def bulk_archive_allowed(settings: Mapping[str, object]) -> bool:
    """H-07: an organization may turn the grouped archiving off (DOMAIN_MODEL §14, default: on).
    Any value but `true` turns it off (ADR 0036)."""
    return settings.get(_BULK_SETTING, True) is True


def slugify(title: str) -> str:
    """`Le marché de 1958 !` → `le-marche-de-1958`; never empty, 96 characters at most."""
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")[:96].strip("-")
    return slug if len(slug) >= 2 else "document"


def slug_candidates(base: str, attempts: int = 20) -> list[str]:
    """`base`, then `base-2`, `base-3`... within the 96 characters."""
    found = [base]
    for number in range(2, attempts + 1):
        suffix = f"-{number}"
        found.append(f"{base[: 96 - len(suffix)].rstrip('-')}{suffix}")
    return found


def _invalid(field: str) -> KimokoError:
    return KimokoError(
        ErrorCode.VALIDATION_ERROR, field_errors=[FieldError(field, "INVALID", "invalid")]
    )


def validate_slug(slug: str) -> str:
    if not _SLUG.fullmatch(slug):
        raise _invalid("slug")
    return slug


def validate_fields(
    *,
    title: str | None = None,
    description: str | None = None,
    category: str | None = None,
    doc_type: str | None = None,
    language: str | None = None,
    internal_visibility: str | None = None,
) -> None:
    """Refuse early what the table would refuse with a constraint name."""
    if title is not None and not 1 <= len(title.strip()) <= MAX_TITLE:
        raise _invalid("title")
    for name, value in (
        ("description", description),
        ("category", category),
        ("doc_type", doc_type),
    ):
        if value is not None and len(value) > _MAX_TEXT:
            raise _invalid(name)
    if language is not None and not _LANGUAGE.fullmatch(language):
        raise _invalid("language")
    if internal_visibility is not None and internal_visibility not in VISIBILITIES:
        raise _invalid("internal_visibility")
