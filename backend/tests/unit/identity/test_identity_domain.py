"""Pure rules of `identity`: second factor of sensitive roles (SEC-01), profile of a new user."""

from __future__ import annotations

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.modules.identity.api import (
    SENSITIVE_ROLES,
    require_second_factor,
    requires_second_factor,
)
from kimoko.modules.identity.domain.profile import NewUserProfile, new_user_profile


def test_sensitive_roles_are_those_of_the_security_model():
    assert {"org_admin", "archivist", "central_supervisor", "platform_operator"} == SENSITIVE_ROLES


@pytest.mark.parametrize("role", sorted(SENSITIVE_ROLES))
def test_sensitive_role_without_second_factor_is_refused(role: str):
    with pytest.raises(KimokoError) as refused:
        require_second_factor(["author", role], mfa=False)
    assert refused.value.code is ErrorCode.MFA_REQUIRED
    assert refused.value.status == 403
    require_second_factor([role], mfa=True)


@pytest.mark.parametrize("roles", [[], ["visitor"], ["author", "guest_contributor"]])
def test_other_roles_need_no_second_factor(roles: list[str]):
    assert not requires_second_factor(roles)
    require_second_factor(roles, mfa=False)


def _profile(
    *,
    email: str | None = "membre@example.org",
    display_name: str | None = "Membre fictif",
    locale: str | None = "fr",
) -> NewUserProfile:
    return new_user_profile(
        subject="sub-1",
        email=email,
        display_name=display_name,
        locale=locale,
        supported_locales=("fr", "en"),
        default_locale="fr",
    )


def test_profile_comes_from_the_token():
    profile = _profile(locale="en-GB")
    assert (profile.keycloak_sub, profile.display_name, profile.email, profile.locale) == (
        "sub-1",
        "Membre fictif",
        "membre@example.org",
        "en",
    )


def test_profile_defaults():
    profile = _profile(display_name=None, locale="pt-BR")
    assert profile.display_name == "membre@example.org"
    assert profile.locale == "fr"
    assert _profile(locale=None).locale == "fr"


def test_token_without_email_cannot_create_an_account():
    with pytest.raises(KimokoError) as refused:
        _profile(email=None)
    assert refused.value.code is ErrorCode.UNAUTHENTICATED
