"""The declaration of responsibility an author accepts to authorise a publication (E10.1; R14).

The text is versioned: the version in force is the one the author accepts, kept with the
authorisation (`publication_authorization.declaration_version`). The text itself is a message of
the catalogue (`publication.declaration.<version>`), so a new version is a new key, never an edit.
"""

from __future__ import annotations

from typing import Final

from kimoko.core.errors import ErrorCode, FieldError, KimokoError

__all__ = ["CURRENT_DECLARATION_VERSION", "declaration_key", "require_declaration"]

CURRENT_DECLARATION_VERSION: Final = "2026-11"


def declaration_key(version: str) -> str:
    return f"publication.declaration.{version}"


def require_declaration(version: str, accepted: bool) -> None:
    """`DECLARATION_REQUIRED` (422) unless the declaration in force is accepted."""
    if not accepted or version != CURRENT_DECLARATION_VERSION:
        raise KimokoError(
            ErrorCode.DECLARATION_REQUIRED,
            field_errors=[FieldError("declaration_accepted", "DECLARATION_REQUIRED", "invalid")],
        )
