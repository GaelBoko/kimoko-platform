"""Window of the anomalies and rule of the platform aggregates (E13.5b, ADR 0094; SEC-01)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from kimoko.core.errors import KimokoError
from kimoko.core.security.access import AccessPolicy, PolicyRegistry
from kimoko.core.security.permissions import Grant, Permission
from kimoko.core.tenancy import TenantContext
from kimoko.modules.admin.api import register_policies
from kimoko.modules.admin.domain.chains import AuditChain
from kimoko.modules.admin.domain.supervision import (
    DEFAULT_WINDOW,
    PLATFORM_AGGREGATES,
    anomaly_window_start,
)
from kimoko.modules.admin.policies import PlatformAggregatesRule
from kimoko.modules.identity.api import SECOND_FACTOR

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
ORG = UUID("0193a1b2-0000-7000-8000-00000000d001")
USER = UUID("0193a1b2-0000-7000-8000-00000000d002")


def test_the_window_defaults_to_thirty_days_and_is_bounded():
    assert anomaly_window_start(None, NOW) == NOW - DEFAULT_WINDOW
    assert anomaly_window_start(NOW - timedelta(days=365), NOW) == NOW - timedelta(days=365)
    assert anomaly_window_start(NOW, NOW) == NOW
    assert anomaly_window_start(NOW - timedelta(days=365, seconds=1), NOW) is None
    assert anomaly_window_start(NOW + timedelta(seconds=1), NOW) is None
    assert anomaly_window_start(NOW.replace(tzinfo=None), NOW) is None


def test_the_aggregate_grant_reaches_the_platform_aggregates_from_the_platform_only():
    rule = PlatformAggregatesRule()
    platform = TenantContext.for_platform(USER, ["central_supervisor"], mfa=True)
    member = TenantContext.for_member(ORG, USER, ["org_admin"], mfa=True)
    assert rule.allows(platform, Grant.AGGREGATE, PLATFORM_AGGREGATES)
    assert not rule.allows(member, Grant.AGGREGATE, PLATFORM_AGGREGATES)
    assert not rule.allows(platform, Grant.ALL, PLATFORM_AGGREGATES)
    assert not rule.allows(platform, Grant.PLATFORM_CHAIN, PLATFORM_AGGREGATES)
    # Any other resource: the decision `AccessPolicy` takes without a rule (`all` only).
    assert rule.allows(member, Grant.ALL, AuditChain(ORG))
    assert not rule.allows(platform, Grant.AGGREGATE, AuditChain(None))


def _code(context: TenantContext, permission: Permission) -> str | None:
    registry = PolicyRegistry()
    register_policies(registry)
    try:
        AccessPolicy(context, registry, SECOND_FACTOR).require(permission, PLATFORM_AGGREGATES)
    except KimokoError as exc:
        return exc.code.value
    return None


def test_who_reads_the_anomalies_and_the_metrics():
    supervisor = TenantContext.for_platform(USER, ["central_supervisor"], mfa=True)
    operator = TenantContext.for_platform(USER, ["platform_operator"], mfa=True)
    without_mfa = TenantContext.for_platform(USER, ["central_supervisor"], mfa=False)
    admin = TenantContext.for_member(ORG, USER, ["org_admin"], mfa=True)
    anomalies, metrics = Permission.AUDIT_READ, Permission.PLATFORM_METRICS_READ
    assert _code(supervisor, anomalies) is None
    assert _code(supervisor, metrics) is None
    assert _code(operator, metrics) is None
    assert _code(operator, anomalies) == "FORBIDDEN_ACTION"
    assert _code(without_mfa, anomalies) == "MFA_REQUIRED"
    assert _code(admin, anomalies) == "FORBIDDEN_ACTION"
    assert _code(admin, metrics) == "FORBIDDEN_ACTION"
