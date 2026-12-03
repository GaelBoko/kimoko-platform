"""Static checks of the versioned Keycloak realm (DEP-14, SEC-01, H-26; SECURITY_MODEL.md §4).

Keycloak asks for the second factor; the API decides (SEC-01). These tests keep both sides
consistent: the level of authentication named in `OIDC_MFA_ACR_VALUES`, the `amr` values that
`kimoko.core.security.tokens` accepts, and the sensitive roles of `kimoko.modules.identity`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from kimoko.core.config import ApiSettings
from kimoko.core.security.tokens import SECOND_FACTOR_AMR
from kimoko.modules.identity.api import SENSITIVE_ROLES

KEYCLOAK = Path(__file__).resolve().parents[3] / "infra" / "keycloak"
REALM: dict[str, Any] = json.loads((KEYCLOAK / "realm-kimoko.json").read_text(encoding="utf-8"))
MFA_GROUP = "mfa-required"
# infra/compose/README.md: dev account -> role it is aimed at.
DEV_ACCOUNTS = {
    "visitor": "visitor",
    "author": "author",
    "guest": "guest_contributor",
    "archivist": "archivist",
    "admin": "org_admin",
    "supervisor": "central_supervisor",
    "operator": "platform_operator",
}


def _flow(alias: str) -> dict[str, Any]:
    return next(f for f in REALM["authenticationFlows"] if f["alias"] == alias)


def _config(alias: str) -> dict[str, str]:
    return next(c["config"] for c in REALM["authenticatorConfig"] if c["alias"] == alias)


def _executions(alias: str) -> list[dict[str, Any]]:
    return sorted(_flow(alias)["authenticationExecutions"], key=lambda e: e["priority"])


def _subflow(execution: dict[str, Any]) -> str:
    assert execution["authenticatorFlow"] is True
    return str(execution["flowAlias"])


def _levels() -> dict[str, int]:
    return {
        name: int(level) for name, level in json.loads(REALM["attributes"]["acr.loa.map"]).items()
    }


def test_browser_flow_is_the_kimoko_flow():
    assert REALM["browserFlow"] == "kimoko browser"
    top = _flow("kimoko browser")
    assert top["topLevel"] is True
    assert [
        e.get("authenticator") or e.get("flowAlias") for e in _executions("kimoko browser")
    ] == [
        "auth-cookie",
        "identity-provider-redirector",
        "kimoko forms",
    ]


def test_strong_level_is_the_one_the_api_accepts():
    """`acr = mfa` (H-26): the strong level of the realm is in the default OIDC_MFA_ACR_VALUES."""
    levels = _levels()
    default_acr = ApiSettings.model_fields["oidc_mfa_acr_values"].default
    strong = {name for name, level in levels.items() if level >= 2}
    assert strong
    assert strong <= set(default_acr)
    weak = {name for name, level in levels.items() if level < 2}
    assert weak.isdisjoint(default_acr)


def test_each_level_has_its_conditional_subflow():
    levels = _levels()
    forms = _executions("kimoko forms")
    assert all(e["requirement"] == "CONDITIONAL" for e in forms)
    seen = set()
    for execution in forms:
        condition, *_ = _executions(_subflow(execution))
        assert condition["authenticator"] == "conditional-level-of-authentication"
        assert condition["requirement"] == "REQUIRED"
        seen.add(int(_config(condition["authenticatorConfig"])["loa-condition-level"]))
    assert seen == set(levels.values())


def _second_factor_flow(alias: str) -> None:
    """WebAuthn when the account has one, otherwise OTP. OTP sits alone and REQUIRED in its
    subflow so that Keycloak 26.0 enrols TOTP during the login of an account without second
    factor (as an ALTERNATIVE, an unconfigured method makes the login fail)."""
    webauthn, otp_flow = _executions(alias)
    assert (webauthn["authenticator"], webauthn["requirement"]) == (
        "webauthn-authenticator",
        "ALTERNATIVE",
    )
    assert otp_flow["requirement"] == "ALTERNATIVE"
    (otp,) = _executions(_subflow(otp_flow))
    assert (otp["authenticator"], otp["requirement"]) == ("auth-otp-form", "REQUIRED")
    for method in (webauthn, otp):
        # The amr mapper reports these values; the API must count them as a second factor.
        assert (
            _config(method["authenticatorConfig"])["default.reference.value"] in SECOND_FACTOR_AMR
        )


def test_sensitive_accounts_must_present_a_second_factor():
    level_pwd = _executions("kimoko level pwd")
    password = level_pwd[1]
    assert password["authenticator"] == "auth-username-password-form"
    assert _config(password["authenticatorConfig"])["default.reference.value"] == "pwd"
    sensitive = level_pwd[2]
    assert sensitive["requirement"] == "CONDITIONAL"
    condition, factor = _executions(_subflow(sensitive))
    assert condition["authenticator"] == "conditional-user-role"
    assert condition["requirement"] == "REQUIRED"
    role_config = _config(condition["authenticatorConfig"])
    assert role_config == {"condUserRole": MFA_GROUP, "negate": "false"}
    assert factor["requirement"] == "REQUIRED"
    _second_factor_flow(_subflow(factor))


def test_strong_level_requires_a_second_factor():
    condition, factor = _executions("kimoko level mfa")
    assert condition["authenticator"] == "conditional-level-of-authentication"
    assert factor["requirement"] == "REQUIRED"
    _second_factor_flow(_subflow(factor))


def test_mfa_group_carries_the_condition_role_and_no_permission():
    (role,) = REALM["roles"]["realm"]
    assert role["name"] == MFA_GROUP
    group = next(g for g in REALM["groups"] if g["name"] == MFA_GROUP)
    assert group["realmRoles"] == [MFA_GROUP]
    # Kimoko roles are never stored in Keycloak (CLAUDE.md §10.1).
    names = {r["name"] for r in REALM["roles"]["realm"]}
    assert names.isdisjoint({*SENSITIVE_ROLES, "visitor", "author", "guest_contributor"})


def test_access_token_carries_amr_and_audience():
    web = next(c for c in REALM["clients"] if c["clientId"] == "kimoko-web")
    mappers = {m["protocolMapper"]: m["config"] for m in web["protocolMappers"]}
    assert mappers["oidc-amr-mapper"]["access.token.claim"] == "true"
    assert mappers["oidc-audience-mapper"]["included.client.audience"] == "kimoko-api"
    assert web["publicClient"] is True
    assert web["directAccessGrantsEnabled"] is False
    assert web["attributes"]["pkce.code.challenge.method"] == "S256"


def test_dev_accounts_of_sensitive_roles_join_the_mfa_group():
    script = (KEYCLOAK / "dev" / "create-dev-users.sh").read_text(encoding="utf-8")
    loop = re.search(r"search=mfa-required.*?\nfor account in ([a-z ]+); do", script, re.S)
    assert loop is not None
    joined = set(loop.group(1).split())
    assert {DEV_ACCOUNTS[account] for account in joined} == SENSITIVE_ROLES


@pytest.mark.parametrize("path", sorted(KEYCLOAK.rglob("*.json")))
def test_realm_holds_no_secret(path: Path):
    text = path.read_text(encoding="utf-8")
    for match in re.finditer(r'"secret"\s*:\s*"([^"]*)"', text):
        assert re.fullmatch(r"\$\{[A-Z_]+\}", match.group(1)), "secret injected at import only"
