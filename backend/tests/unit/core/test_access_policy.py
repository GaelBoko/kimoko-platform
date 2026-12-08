"""`AccessPolicy` (SECURITY_MODEL.md §6): decisions, 404 versus 403 (API-02), SQL filter before
ordering and counting (INV-4), second factor (SEC-01), `can` object (API-04).

The document rule below is a test double of what `documents/policies.py` will register (E4).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import UUID

import pytest
from sqlalchemy import Column, ColumnElement, MetaData, Table, false, or_, select, true
from sqlalchemy.dialects import postgresql
from sqlalchemy.types import Boolean, Uuid

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import MissingTenantContextError, TenantContext

ORG = UUID("01930000-0000-7000-8000-000000000001")
ALICE = UUID("01930000-0000-7000-8000-00000000000a")
BOB = UUID("01930000-0000-7000-8000-00000000000b")

SENSITIVE = frozenset({"org_admin", "archivist", "central_supervisor", "platform_operator"})


class FakeSecondFactor:
    """Same contract as `identity` (SEC-01)."""

    def requires(self, role_codes: Iterable[str]) -> bool:
        return not SENSITIVE.isdisjoint(role_codes)

    def require(self, role_codes: Iterable[str], *, mfa: bool) -> None:
        if not mfa and self.requires(role_codes):
            raise KimokoError(ErrorCode.MFA_REQUIRED)


@dataclass(frozen=True)
class Doc:
    author_id: UUID
    institutional: bool = False
    invitees: frozenset[UUID] = field(default_factory=frozenset)
    archived: bool = True


DOC = Table(
    "document",
    MetaData(),
    Column("id", Uuid),
    Column("author_id", Uuid),
    Column("is_institutional", Boolean),
)


class DocRule:
    read_permission = Permission.DOCUMENT_READ

    def allows(self, context: TenantContext, grant: Grant, resource: object) -> bool:
        assert isinstance(resource, Doc)
        user = context.user_id
        return {
            Grant.ALL: True,
            Grant.OWN: resource.author_id == user,
            Grant.INVITED: user in resource.invitees,
            Grant.INSTITUTIONAL: resource.institutional,
            Grant.OWN_OR_ORG_ARCHIVED: resource.author_id == user or resource.archived,
        }.get(grant, False)

    def predicate(self, context: TenantContext, grants: frozenset[Grant]) -> ColumnElement[bool]:
        if Grant.ALL in grants:
            return true()
        parts: list[ColumnElement[bool]] = []
        if grants & {Grant.OWN, Grant.OWN_OR_ORG_ARCHIVED}:
            parts.append(DOC.c.author_id == context.user_id)
        if Grant.INSTITUTIONAL in grants:
            parts.append(DOC.c.is_institutional)
        return or_(false(), *parts)


def _registry() -> PolicyRegistry:
    registry = PolicyRegistry()
    registry.register(
        [Permission.DOCUMENT_READ, Permission.PAGE_ARCHIVE, Permission.DOCUMENT_SEAL], DocRule()
    )
    return registry


def _policy(*roles: str, mfa: bool = True, user: UUID = ALICE) -> AccessPolicy:
    context = TenantContext.for_member(ORG, user, roles, mfa=mfa)
    return AccessPolicy(context, _registry(), FakeSecondFactor())


def _code(error: pytest.ExceptionInfo[KimokoError]) -> ErrorCode:
    return error.value.code


def test_no_context_no_policy():
    with pytest.raises(MissingTenantContextError):
        AccessPolicy(None, PolicyRegistry(), FakeSecondFactor())


def test_registering_two_rules_for_one_permission_is_refused():
    registry = _registry()
    with pytest.raises(ValueError, match="already registered"):
        registry.register([Permission.DOCUMENT_READ], DocRule())


# --- require: 404 versus 403 (API-02) ----------------------------------------------------------


def test_author_acts_on_own_document():
    _policy("author").require(Permission.PAGE_ARCHIVE, Doc(author_id=ALICE))


def test_unreadable_resource_is_not_found():
    draft_of_bob = Doc(author_id=BOB, archived=False)
    with pytest.raises(KimokoError) as refused:
        _policy("author").require(Permission.PAGE_ARCHIVE, draft_of_bob)
    assert _code(refused) is ErrorCode.NOT_FOUND


def test_readable_resource_without_the_action_is_forbidden():
    archived_of_bob = Doc(author_id=BOB, archived=True)  # H-21: readable by the org's authors
    with pytest.raises(KimokoError) as refused:
        _policy("author").require(Permission.PAGE_ARCHIVE, archived_of_bob)
    assert _code(refused) is ErrorCode.FORBIDDEN_ACTION


def test_reading_an_unreadable_resource_is_not_found():
    with pytest.raises(KimokoError) as refused:
        _policy("visitor").require(Permission.DOCUMENT_READ, Doc(author_id=BOB))
    assert _code(refused) is ErrorCode.NOT_FOUND


def test_guest_contributor_is_decided_on_the_document():
    invited = Doc(author_id=BOB, archived=False, invitees=frozenset({ALICE}))
    _policy("visitor").require(Permission.DOCUMENT_READ, invited)
    with pytest.raises(KimokoError) as refused:
        _policy("visitor").require(Permission.PAGE_ARCHIVE, invited)  # H-08
    assert _code(refused) is ErrorCode.FORBIDDEN_ACTION


def test_institutional_grant_needs_an_institutional_resource():
    _policy("org_admin").require(Permission.DOCUMENT_SEAL, Doc(BOB, institutional=True))
    with pytest.raises(KimokoError) as refused:
        _policy("org_admin").require(Permission.DOCUMENT_SEAL, Doc(BOB))
    assert _code(refused) is ErrorCode.FORBIDDEN_ACTION


def test_organization_action_without_resource():
    _policy("org_admin").require(Permission.ORG_MEMBERS_MANAGE)
    for roles in [(), ("visitor",), ("author", "archivist")]:
        with pytest.raises(KimokoError) as refused:
            _policy(*roles).require(Permission.ORG_MEMBERS_MANAGE)
        assert _code(refused) is ErrorCode.FORBIDDEN_ACTION


def test_qualified_grant_without_registered_rule_is_refused():
    """Fail closed: `own` means nothing until the owning module registers its rule."""
    policy = AccessPolicy(
        TenantContext.for_member(ORG, ALICE, ["author"], mfa=True),
        PolicyRegistry(),
        FakeSecondFactor(),
    )
    with pytest.raises(KimokoError) as refused:
        policy.require(Permission.DOCUMENT_EXPORT, Doc(author_id=ALICE))
    assert _code(refused) is ErrorCode.FORBIDDEN_ACTION
    policy.require(Permission.DOCUMENT_CREATE)


# --- Context scope (INV-5) ---------------------------------------------------------------------


def test_platform_roles_never_act_inside_an_organization():
    """A platform role leaked into `membership_role` grants nothing in an organisation."""
    with pytest.raises(KimokoError) as refused:
        _policy("platform_operator").require(Permission.PUBLICATION_SUSPEND)
    assert _code(refused) is ErrorCode.FORBIDDEN_ACTION


def test_platform_context_ignores_organization_roles():
    context = TenantContext.for_platform(ALICE, ["platform_operator", "org_admin"], mfa=True)
    policy = AccessPolicy(context, _registry(), FakeSecondFactor())
    policy.require(Permission.PLATFORM_ORGANIZATIONS_MANAGE)
    policy.require(Permission.PUBLICATION_SUSPEND)
    for permission in (Permission.ORG_MEMBERS_MANAGE, Permission.DOCUMENT_CREATE):
        with pytest.raises(KimokoError):
            policy.require(permission)
    query = policy.filter_query(Permission.DOCUMENT_READ, select(DOC.c.id))
    assert "false" in _sql(query)


def test_system_actor_has_only_listed_permissions():
    policy = AccessPolicy(
        TenantContext.for_system(ORG, "system:publisher"), _registry(), FakeSecondFactor()
    )
    with pytest.raises(KimokoError) as refused:
        policy.require(Permission.DOCUMENT_CREATE)
    assert _code(refused) is ErrorCode.FORBIDDEN_ACTION
    assert not policy.can(Permission.PUBLIC_READ)


# --- Second factor (SEC-01) --------------------------------------------------------------------


def test_sensitive_role_without_second_factor():
    with pytest.raises(KimokoError) as refused:
        _policy("org_admin", mfa=False).require(Permission.ORG_MEMBERS_MANAGE)
    assert _code(refused) is ErrorCode.MFA_REQUIRED


def test_non_sensitive_role_suffices_without_second_factor():
    _policy("author", "archivist", mfa=False).require(Permission.DOCUMENT_IMPORT)


def test_sensitive_reading_without_second_factor_asks_for_it():
    with pytest.raises(KimokoError) as refused:
        _policy("archivist", mfa=False).require(Permission.DOCUMENT_READ, Doc(BOB))
    assert _code(refused) is ErrorCode.MFA_REQUIRED


def test_second_factor_never_unlocks_a_refusal():
    with pytest.raises(KimokoError) as refused:
        _policy("archivist", mfa=False).require(Permission.ORG_MEMBERS_MANAGE)
    assert _code(refused) is ErrorCode.FORBIDDEN_ACTION


def test_lenient_second_factor_policy_still_refuses():
    class Lenient(FakeSecondFactor):
        def require(self, role_codes: Iterable[str], *, mfa: bool) -> None:
            return None

    context = TenantContext.for_member(ORG, ALICE, ["org_admin"], mfa=False)
    policy = AccessPolicy(context, _registry(), Lenient())
    with pytest.raises(KimokoError) as refused:
        policy.require(Permission.ORG_MEMBERS_MANAGE)
    assert _code(refused) is ErrorCode.MFA_REQUIRED


# --- filter_query (INV-4) ----------------------------------------------------------------------


def _sql(query: object) -> str:
    compiled = query.compile(dialect=postgresql.dialect())  # type: ignore[attr-defined]
    return str(compiled).lower()


def test_filter_is_in_the_where_clause_before_order_and_limit():
    query = select(DOC.c.id).order_by(DOC.c.id).limit(10)
    sql = _sql(_policy("author").filter_query(Permission.DOCUMENT_READ, query))
    assert sql.index("where") < sql.index("order by") < sql.index("limit")
    assert "document.author_id =" in sql


def test_filter_without_grant_returns_nothing():
    sql = _sql(_policy("visitor").filter_query(Permission.DOCUMENT_READ, select(DOC.c.id)))
    assert "where false" in sql


def test_filter_of_an_organization_permission_without_rule():
    query = select(DOC.c.id)
    assert _policy("org_admin").filter_query(Permission.AUDIT_VERIFY, query) is query
    assert "where false" in _sql(_policy("author").filter_query(Permission.AUDIT_VERIFY, query))


def test_filter_with_only_a_blocked_sensitive_role_asks_for_second_factor():
    with pytest.raises(KimokoError) as refused:
        _policy("archivist", mfa=False).filter_query(Permission.DOCUMENT_READ, select(DOC.c.id))
    assert _code(refused) is ErrorCode.MFA_REQUIRED


def test_filter_asks_for_second_factor_when_a_sensitive_role_would_widen_it():
    with pytest.raises(KimokoError) as refused:
        _policy("author", "archivist", mfa=False).filter_query(
            Permission.DOCUMENT_READ, select(DOC.c.id)
        )
    assert _code(refused) is ErrorCode.MFA_REQUIRED
    # Same grant through a non-sensitive role: nothing to widen, no second factor needed.
    query = _policy("author", "org_admin", mfa=False).filter_query(
        Permission.DOCUMENT_CREATE, select(DOC.c.id)
    )
    assert "where" not in _sql(query)


# --- can (API-04) ------------------------------------------------------------------------------


def test_can_map_reflects_the_decisions():
    policy = _policy("author")
    actions = {"archive": Permission.PAGE_ARCHIVE, "seal": Permission.DOCUMENT_SEAL}
    assert policy.can_map(actions, Doc(author_id=ALICE)) == {"archive": True, "seal": True}
    assert policy.can_map(actions, Doc(author_id=BOB)) == {"archive": False, "seal": False}


def test_can_ignores_the_missing_second_factor():
    policy = _policy("org_admin", mfa=False)
    assert policy.can(Permission.ORG_MEMBERS_MANAGE)
    assert not policy.can(Permission.DOCUMENT_IMPORT)


def test_holds_role_follows_the_second_factor_rule():
    """Roles named by data (validation transitions) obey SEC-01 like the matrix."""
    assert _policy("author", mfa=False).holds_role({"author"})
    assert not _policy("author").holds_role({"archivist"})
    assert _policy("archivist").holds_role({"archivist"})
    assert _policy("author", "archivist", mfa=False).holds_role({"author", "archivist"})
    with pytest.raises(KimokoError) as refused:
        _policy("author", "archivist", mfa=False).holds_role({"archivist"})
    assert _code(refused) is ErrorCode.MFA_REQUIRED
