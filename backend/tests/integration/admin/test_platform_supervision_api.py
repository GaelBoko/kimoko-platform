# ruff: noqa: F811  (fixtures imported by name)
"""`GET /platform/anomalies` and `GET /platform/metrics` (E13.5b, ADR 0094; INV-4, INV-5, INV-9).

Real private application, role `app_rw`, real `SECURITY DEFINER` functions. Rights: anomalies
for `central_supervisor` only (`audit.read`, grant `aggregate`), metrics for both platform roles
(`platform.metrics.read`); second factor required (SEC-01); the platform context refuses
`X-Organization-Id` (422); an organisation role, even org_admin, is `403`. The responses hold
organisation identifiers, slugs, names and integers only.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

import httpx
import pytest

from kimoko.core import clock
from kimoko.main_api import PREFIX
from tests.integration.admin.test_audit_verify_api import client, people  # noqa: F401
from tests.integration.identity.test_me_api import ORG_B, ORG_C, _headers

pytestmark = pytest.mark.docker

ANOMALIES = f"{PREFIX}/platform/anomalies"
METRICS = f"{PREFIX}/platform/metrics"
ANOMALY_KEYS = {
    "organization_id",
    "slug",
    "name",
    "is_canary",
    "checks_failed",
    "checks_uncertain",
    "reports_open",
    "fixity_failures",
}
METRIC_KEYS = {
    "organization_id",
    "slug",
    "name",
    "is_canary",
    "archived_pages",
    "active_members",
}


async def test_the_supervisor_reads_the_anomalies_of_every_organisation(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    response = await client.get(ANOMALIES, headers=_headers("sub-sup+mfa"))
    assert response.status_code == 200, response.text
    body = response.json()
    items = {UUID(item["organization_id"]): item for item in body["items"]}
    assert {ORG_B, ORG_C} <= set(items)
    for item in items.values():
        assert set(item) == ANOMALY_KEYS
        assert item["is_canary"] is False
        for key in ANOMALY_KEYS - {"organization_id", "slug", "name", "is_canary"}:
            assert isinstance(item[key], int), key
            assert item[key] >= 0, key
    assert items[ORG_B]["slug"] == "org-b"


async def test_both_platform_roles_read_the_pilot_metrics(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    for subject in ("sub-sup+mfa", "sub-op+mfa"):
        response = await client.get(METRICS, headers=_headers(subject))
        assert response.status_code == 200, (subject, response.text)
        items = {UUID(item["organization_id"]): item for item in response.json()["items"]}
        assert set(items[ORG_B]) == METRIC_KEYS
        # B: an administrator and an author, active; C: an administrator (fixture `people`).
        assert items[ORG_B]["active_members"] == 2
        assert items[ORG_C]["active_members"] == 1
        assert items[ORG_B]["archived_pages"] == 0


async def test_the_operator_does_not_read_the_anomalies(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    refused = await client.get(ANOMALIES, headers=_headers("sub-op+mfa"))
    assert (refused.status_code, refused.json()["code"]) == (403, "FORBIDDEN_ACTION")


async def test_the_platform_routes_refuse_organisation_roles_headers_and_no_second_factor(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    for url in (ANOMALIES, METRICS):
        for subject in ("sub-ada+mfa", "sub-ben"):  # org_admin and author of B
            refused = await client.get(url, headers=_headers(subject))
            assert (refused.status_code, refused.json()["code"]) == (403, "FORBIDDEN_ACTION")
        with_header = await client.get(url, headers=_headers("sub-sup+mfa", ORG_B))
        assert (with_header.status_code, with_header.json()["code"]) == (422, "VALIDATION_ERROR")
        assert with_header.json()["errors"][0]["field"] == "X-Organization-Id"
        without_mfa = await client.get(url, headers=_headers("sub-sup"))
        assert (without_mfa.status_code, without_mfa.json()["code"]) == (403, "MFA_REQUIRED")
        assert (await client.get(url)).status_code == 401


async def test_the_window_of_the_anomalies_is_bounded(
    client: httpx.AsyncClient, people: dict[str, UUID]
):
    now = clock.now()
    headers = _headers("sub-sup+mfa")
    default = await client.get(ANOMALIES, headers=headers)
    assert default.status_code == 200
    start = datetime.fromisoformat(default.json()["since"].replace("Z", "+00:00"))
    assert abs(now - timedelta(days=30) - start) < timedelta(minutes=5)
    within = (now - timedelta(days=364)).isoformat()
    assert (
        await client.get(ANOMALIES, params={"since": within}, headers=headers)
    ).status_code == 200
    for since in (
        (now - timedelta(days=366)).isoformat(),  # more than a year
        (now + timedelta(days=1)).isoformat(),  # in the future
        (now - timedelta(days=1)).replace(tzinfo=None).isoformat(),  # no time zone
        "hier",
    ):
        refused = await client.get(ANOMALIES, params={"since": since}, headers=headers)
        assert (refused.status_code, refused.json()["code"]) == (422, "VALIDATION_ERROR"), since
