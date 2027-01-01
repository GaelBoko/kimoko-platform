"""Rule of `audit.read` on the journal and shape of its query (E13.1a; INV-4, INV-5, ADR 0099)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy.dialects import postgresql

from kimoko.core.audit import AuditFilters, entries_query
from kimoko.core.errors import KimokoError
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.security.permissions import Permission
from kimoko.core.tenancy import TenantContext
from kimoko.modules.admin.api import register_policies
from kimoko.modules.admin.domain.chains import AuditChain
from kimoko.modules.identity.api import SECOND_FACTOR

ORG = UUID("0193a1b2-0000-7000-8000-00000000e001")
OTHER = UUID("0193a1b2-0000-7000-8000-00000000e002")
USER = UUID("0193a1b2-0000-7000-8000-00000000e003")
ADMIN = TenantContext.for_member(ORG, USER, ["org_admin"], mfa=True)


def _policy(context: TenantContext) -> AccessPolicy:
    registry = PolicyRegistry()
    register_policies(registry)
    return AccessPolicy(context, registry, SECOND_FACTOR)


def _code(context: TenantContext, chain: AuditChain) -> str | None:
    try:
        _policy(context).require(Permission.AUDIT_READ, chain)
    except KimokoError as exc:
        return exc.code.value
    return None


def _sql(context: TenantContext, filters: AuditFilters, before: int | None = None) -> str:
    query = _policy(context).filter_query(
        Permission.AUDIT_READ, entries_query(ORG, filters, before=before, limit=51)
    )
    return " ".join(str(query.compile(dialect=postgresql.dialect())).split())


def test_an_archivist_reads_the_journal_like_the_matrix_says_with_the_second_factor():
    archivist = TenantContext.for_member(ORG, USER, ["archivist"], mfa=True)
    assert _code(archivist, AuditChain(ORG)) is None
    assert _code(archivist, AuditChain(OTHER)) == "FORBIDDEN_ACTION"
    without_mfa = TenantContext.for_member(ORG, USER, ["archivist"], mfa=False)
    assert _code(without_mfa, AuditChain(ORG)) == "MFA_REQUIRED"
    assert "organization_id = " in _sql(archivist, AuditFilters())


def test_an_org_admin_reads_the_journal_of_the_active_organisation_only():
    assert _code(ADMIN, AuditChain(ORG)) is None
    assert _code(ADMIN, AuditChain(OTHER)) == "FORBIDDEN_ACTION"
    assert _code(ADMIN, AuditChain(None)) == "FORBIDDEN_ACTION"
    without_mfa = TenantContext.for_member(ORG, USER, ["org_admin"], mfa=False)
    assert _code(without_mfa, AuditChain(ORG)) == "MFA_REQUIRED"


@pytest.mark.parametrize(
    "context",
    [
        TenantContext.for_member(ORG, USER, ["visitor"], mfa=True),
        TenantContext.for_member(ORG, USER, ["author"], mfa=True),
        TenantContext.for_platform(USER, ["central_supervisor"], mfa=True),
        TenantContext.for_platform(USER, ["platform_operator"], mfa=True),
        TenantContext.for_system(ORG, "system:publisher"),
    ],
)
def test_no_other_role_reads_it_by_decision_or_by_query(context: TenantContext):
    assert _code(context, AuditChain(ORG)) == "FORBIDDEN_ACTION"
    assert "false" in _sql(context, AuditFilters())


def test_rights_filters_and_cursor_apply_before_the_sort_and_the_limit():
    instant = datetime(2026, 12, 30, tzinfo=UTC)
    where, tail = _sql(
        ADMIN, AuditFilters("page", USER, "PAGE_ARCHIVED", USER, instant, instant), before=9
    ).split(" ORDER BY ")
    for condition in (
        "chain_id = ",
        "object_type = ",
        "object_id = ",
        "operation = ",
        "actor_id = ",
        "occurred_at >= ",
        "occurred_at < ",
        "seq < ",
        "organization_id = ",
    ):
        assert condition in where, condition
    assert tail.startswith("app.audit_log.seq DESC LIMIT")
