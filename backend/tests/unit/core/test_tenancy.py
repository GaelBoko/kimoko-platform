"""`TenantContext` (ARCHITECTURE.md §7): one kind of actor per context, no access by default."""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core.db import DbScope
from kimoko.core.tenancy import (
    ContextKind,
    MissingTenantContextError,
    TenantContext,
    require_context,
)

ORG = UUID("01930000-0000-7000-8000-000000000001")
USER = UUID("01930000-0000-7000-8000-000000000002")


def test_member_context_maps_to_the_organization_scope():
    context = TenantContext.for_member(ORG, USER, ["author", "author"], mfa=False)
    assert context.kind is ContextKind.ORGANIZATION
    assert context.roles == frozenset({"author"})
    assert context.db_scope() == DbScope.for_organization(ORG, USER)


def test_platform_context_has_no_organization():
    context = TenantContext.for_platform(USER, ["platform_operator"], mfa=True)
    assert context.db_scope() == DbScope.for_platform(USER)
    with pytest.raises(ValueError, match="DB-04"):
        TenantContext(ContextKind.PLATFORM, ORG, USER, frozenset())


def test_system_context_is_a_named_actor_of_one_organization():
    context = TenantContext.for_system(ORG, "system:publisher")
    assert context.db_scope() == DbScope.for_organization(ORG, None)
    for actor in ("publisher", "system:", "system:Publisher", "admin"):
        with pytest.raises(ValueError, match="system:<name>"):
            TenantContext.for_system(ORG, actor)
    with pytest.raises(ValueError, match="neither user"):
        TenantContext(ContextKind.SYSTEM, ORG, USER, frozenset(), system_actor="system:ingest")


def test_member_and_system_contexts_need_an_organization():
    with pytest.raises(ValueError, match="INV-5"):
        TenantContext(ContextKind.ORGANIZATION, None, USER, frozenset())
    with pytest.raises(ValueError, match="has a user"):
        TenantContext(ContextKind.ORGANIZATION, ORG, None, frozenset())


def test_absent_context_is_a_defect_not_an_access():
    with pytest.raises(MissingTenantContextError):
        require_context(None)
    context = TenantContext.for_member(ORG, USER, [], mfa=False)
    assert require_context(context) is context
