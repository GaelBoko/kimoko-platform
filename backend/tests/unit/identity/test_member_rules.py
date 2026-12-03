"""Rules of member management (domain/members.py; API-05, DOMAIN_MODEL.md §2.4)."""

from __future__ import annotations

from uuid import UUID

from kimoko.modules.identity.domain.members import invalid_roles, leaves_no_admin, role_change

ASSIGNABLE = frozenset({"visitor", "author", "archivist", "org_admin"})
A = UUID("0193a1b2-0000-7000-8000-00000000000a")
B = UUID("0193a1b2-0000-7000-8000-00000000000b")


def test_only_assignable_roles_are_accepted():
    requested = ["author", "validator", "platform_operator", "guest_contributor", "nope"]
    assert invalid_roles(requested, ASSIGNABLE, main_organization=False) == requested[1:]
    assert invalid_roles(["org_admin", "archivist"], ASSIGNABLE, main_organization=False) == []


def test_visitor_exists_in_the_main_organization_only():
    assert invalid_roles(["visitor"], ASSIGNABLE, main_organization=False) == ["visitor"]
    assert invalid_roles(["visitor"], ASSIGNABLE, main_organization=True) == []


def test_role_change_lists_grants_and_revocations():
    change = role_change(frozenset({"author", "archivist"}), frozenset({"author", "org_admin"}))
    assert change.granted == {"org_admin"}
    assert change.revoked == {"archivist"}


def test_the_last_administrator_cannot_go():
    assert leaves_no_admin(frozenset({A}), A, target_keeps_admin=False)
    assert not leaves_no_admin(frozenset({A}), A, target_keeps_admin=True)
    assert not leaves_no_admin(frozenset({A, B}), A, target_keeps_admin=False)
    assert not leaves_no_admin(frozenset({A}), B, target_keeps_admin=False)
