"""Second factor for sensitive roles (SECURITY_MODEL.md §4.2, §5.1; SEC-01).

Keycloak asks for the second factor (DEP-14), but the application decides: a role listed here is
never exercised with a token that does not attest a second factor, even when Keycloak is
misconfigured. E1.3 (`AccessPolicy`) calls `require_second_factor` with the roles that grant the
requested permission.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from kimoko.core.errors import ErrorCode, KimokoError

# SECURITY_MODEL.md §4.2: MFA mandatory for these roles, recommended for the others.
SENSITIVE_ROLES: Final = frozenset(
    {"org_admin", "archivist", "central_supervisor", "platform_operator"}
)


def requires_second_factor(role_codes: Iterable[str]) -> bool:
    return not SENSITIVE_ROLES.isdisjoint(role_codes)


def require_second_factor(role_codes: Iterable[str], *, mfa: bool) -> None:
    """`403 MFA_REQUIRED` when a sensitive role would be exercised without a second factor."""
    if not mfa and requires_second_factor(role_codes):
        raise KimokoError(ErrorCode.MFA_REQUIRED)
