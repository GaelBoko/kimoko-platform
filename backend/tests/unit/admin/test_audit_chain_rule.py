"""Rule of `audit.verify` on a journal chain (E2.2b; SECURITY_MODEL.md §5.3, INV-5, DB-04)."""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core.errors import KimokoError, NotFoundError
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import TenantContext
from kimoko.modules.admin.api import register_policies
from kimoko.modules.admin.domain.chains import AuditChain
from kimoko.modules.admin.policies import AuditChainRule
from kimoko.modules.identity.api import SECOND_FACTOR

ORG = UUID("0193a1b2-0000-7000-8000-00000000c001")
OTHER = UUID("0193a1b2-0000-7000-8000-00000000c002")
USER = UUID("0193a1b2-0000-7000-8000-00000000c003")


def _policy(context: TenantContext) -> AccessPolicy:
    registry = PolicyRegistry()
    register_policies(registry)
    return AccessPolicy(context, registry, SECOND_FACTOR)


def _code(policy: AccessPolicy, chain: AuditChain) -> str | None:
    try:
        policy.require(Permission.AUDIT_VERIFY, chain)
    except NotFoundError:
        return "NOT_FOUND"
    except KimokoError as exc:
        return exc.code.value
    return None


def test_an_org_admin_verifies_the_chain_of_the_active_organisation_only():
    policy = _policy(TenantContext.for_member(ORG, USER, ["org_admin"], mfa=True))
    assert _code(policy, AuditChain(ORG)) is None
    assert _code(policy, AuditChain(OTHER)) == "FORBIDDEN_ACTION"
    assert _code(policy, AuditChain(None)) == "FORBIDDEN_ACTION"


def test_the_platform_operator_verifies_the_platform_chain_only():
    policy = _policy(TenantContext.for_platform(USER, ["platform_operator"], mfa=True))
    assert _code(policy, AuditChain(None)) is None
    assert _code(policy, AuditChain(ORG)) == "FORBIDDEN_ACTION"


@pytest.mark.parametrize(
    "context",
    [
        TenantContext.for_member(ORG, USER, ["author", "archivist"], mfa=True),
        TenantContext.for_platform(USER, ["central_supervisor"], mfa=True),
        TenantContext.for_system(ORG, "system:publisher"),
    ],
)
def test_no_other_role_verifies_a_chain(context: TenantContext):
    assert _code(_policy(context), AuditChain(context.organization_id)) == "FORBIDDEN_ACTION"


def test_a_sensitive_role_needs_its_second_factor():
    policy = _policy(TenantContext.for_member(ORG, USER, ["org_admin"], mfa=False))
    assert _code(policy, AuditChain(ORG)) == "MFA_REQUIRED"


def test_the_sql_predicate_matches_the_decision():
    rule = AuditChainRule()
    member = TenantContext.for_member(ORG, USER, ["org_admin"], mfa=True)
    platform = TenantContext.for_platform(USER, ["platform_operator"], mfa=True)
    assert "organization_id = " in str(rule.predicate(member, frozenset({Grant.ALL})))
    assert "organization_id IS NULL" in str(
        rule.predicate(platform, frozenset({Grant.PLATFORM_CHAIN}))
    )
    assert str(rule.predicate(member, frozenset({Grant.PLATFORM_CHAIN}))) == "false"
