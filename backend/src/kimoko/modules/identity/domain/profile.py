"""Profile of a member (SECURITY_MODEL.md §4.4, §11.1; DATABASE_DESIGN.md §6).

A user provisioned just in time is built from the claims of a verified token only; roles never
come from the token. The member then edits `display_name`, `orcid` and `locale` (`PATCH /me`).
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Final

from kimoko.core.errors import ErrorCode, KimokoError

# Same pattern as the CHECK of `app_user.orcid` (DATABASE_DESIGN.md §6).
_ORCID: Final = re.compile(r"\d{4}-\d{4}-\d{4}-\d{3}[\dX]")
DISPLAY_NAME_MAX_LENGTH: Final = 200


@dataclass(frozen=True, slots=True)
class NewUserProfile:
    keycloak_sub: str
    display_name: str
    email: str
    locale: str


def new_user_profile(
    *,
    subject: str,
    email: str | None,
    display_name: str | None,
    locale: str | None,
    supported_locales: Collection[str],
    default_locale: str,
) -> NewUserProfile:
    """`app_user.email` is mandatory and Keycloak verifies it (SECURITY_MODEL §4.2): a token
    without e-mail cannot create an account. The locale keeps its primary subtag when the
    interface supports it (H-16)."""
    if email is None:
        raise KimokoError(ErrorCode.UNAUTHENTICATED)
    primary = locale.split("-")[0].lower() if locale else default_locale
    return NewUserProfile(
        keycloak_sub=subject,
        display_name=display_name or email,
        email=email,
        locale=primary if primary in supported_locales else default_locale,
    )


def is_valid_orcid(value: str) -> bool:
    """ORCID iD in its 16-character form with its ISO 7064 MOD 11-2 check character."""
    if _ORCID.fullmatch(value) is None:
        return False
    digits = value.replace("-", "")
    total = 0
    for char in digits[:-1]:
        total = (total + int(char)) * 2
    check = (12 - total % 11) % 11
    return digits[-1] == ("X" if check == 10 else str(check))


def normalize_display_name(value: str) -> str | None:
    """The display name without surrounding or repeated spaces, or None when it is unusable."""
    name = " ".join(value.split())
    if not name or len(name) > DISPLAY_NAME_MAX_LENGTH:
        return None
    return name
