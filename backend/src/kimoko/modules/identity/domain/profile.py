"""Profile of a user provisioned just in time (SECURITY_MODEL.md §4.4, DATABASE_DESIGN.md §6).

Built from the claims of a verified token only; roles never come from the token.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from kimoko.core.errors import ErrorCode, KimokoError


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
