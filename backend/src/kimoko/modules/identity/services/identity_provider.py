"""Identity provider seen by the use cases of `identity` (SECURITY_MODEL.md §4.4, H-27).

Keycloak holds the identity (login, password, second factor); the application holds the roles.
The services only need four things from the provider, behind this interface so that tests use
an in-memory double and the use cases never speak HTTP:

- find or create an account by e-mail (invitation, `kimoko bootstrap`), without any role;
- send the account-setup e-mail (verify the address, choose a password);
- mark an account as requiring a second factor (`mfa-required` group, ADR 0015) when it holds
  a sensitive role, and unmark it when it holds none any more.

Every method is idempotent. A provider failure is `503 SERVICE_UNAVAILABLE`: nothing is
written in the database before the provider has answered, so a retry is safe.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class IdentityAccount:
    """An account of the identity provider: its subject is `app_user.keycloak_sub`."""

    subject: str
    email: str
    # True until the person has confirmed the address and chosen a password (E1.5e): only such
    # an account gets the setup e-mail, an active account is never asked to reset its password.
    needs_setup: bool = False


class IdentityProvider(Protocol):
    async def find_account(self, email: str) -> IdentityAccount | None:
        """The account whose e-mail is exactly `email` (case-insensitive), if any."""
        ...

    async def create_account(self, email: str) -> IdentityAccount:
        """Create the account, or return the existing one with this e-mail."""
        ...

    async def send_setup_email(self, subject: str) -> None:
        """Ask the provider to e-mail the account-setup link (address check, password)."""
        ...

    async def require_second_factor(self, subject: str, *, required: bool) -> None:
        """Put the account in the `mfa-required` group, or take it out (DEP-14)."""
        ...
