"""Rules of invitations (API_SPECIFICATION.md §8.1, SECURITY_MODEL.md §4.4; H-28, ADR 0016).

An `org_admin` invites an e-mail address with roles; the invited person accepts explicitly from
their own account, and only then do the roles exist (H-28). Pure: the organisation settings are
read by the service and passed in.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Final

# H-28 (ADR 0016): an invitation waits 14 days by default. Organisation setting (DOMAIN_MODEL
# §14, CLAUDE.md §9.4), bounded so that a typo can neither expire it at once nor keep it open
# for years.
TTL_SETTING: Final = "invitation.ttl_days"
DEFAULT_TTL_DAYS: Final = 14
MIN_TTL_DAYS: Final = 1
MAX_TTL_DAYS: Final = 90

EMAIL_MAX_LENGTH: Final = 254  # RFC 5321 path limit
# Deliberately loose: Keycloak and the setup e-mail are the real check of the address.
_EMAIL: Final = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str) -> str | None:
    """The address in lower case, without surrounding spaces; None when it is not one.

    Keycloak stores e-mails in lower case (E1.5c): one address, one pending invitation.
    """
    email = value.strip().lower()
    if len(email) > EMAIL_MAX_LENGTH or not _EMAIL.fullmatch(email):
        return None
    return email


def ttl_days(settings: Mapping[str, object]) -> int:
    """Lifetime of an invitation in this organisation; the default when absent or invalid."""
    value = settings.get(TTL_SETTING)
    if isinstance(value, bool) or not isinstance(value, int):
        return DEFAULT_TTL_DAYS
    if not MIN_TTL_DAYS <= value <= MAX_TTL_DAYS:
        return DEFAULT_TTL_DAYS
    return value


def expires_at(now: datetime, settings: Mapping[str, object]) -> datetime:
    return now + timedelta(days=ttl_days(settings))
