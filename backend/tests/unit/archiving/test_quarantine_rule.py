"""`page.quarantine.read`: the two approvers of a withdrawal only (E12.4b3, H-02)."""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core.ids import new_id
from kimoko.core.security.permissions import Grant
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.archiving.policies import PageQuarantineReadRule, QuarantineTarget

ORG, OTHER_ORG = new_id(), new_id()
ADMIN, ARCHIVIST, STRANGER = new_id(), new_id(), new_id()
TARGET = QuarantineTarget(ORG, frozenset({ADMIN, ARCHIVIST}))


def _context(user: UUID, org: UUID = ORG) -> TenantContext:
    return TenantContext(ContextKind.ORGANIZATION, org, user, frozenset({"archivist"}))


@pytest.mark.parametrize(
    ("user", "org", "grant", "expected"),
    [
        (ADMIN, ORG, Grant.REQUEST_APPROVER, True),
        (ARCHIVIST, ORG, Grant.REQUEST_APPROVER, True),
        (STRANGER, ORG, Grant.REQUEST_APPROVER, False),  # an archivist who did not approve
        (ADMIN, ORG, Grant.ALL, False),  # only the approver grant opens the quarantine
        (ADMIN, OTHER_ORG, Grant.REQUEST_APPROVER, False),  # INV-5
    ],
)
def test_only_an_approver_of_the_request_reads_the_quarantine(
    user: UUID, org: UUID, grant: Grant, expected: bool
) -> None:
    assert PageQuarantineReadRule().allows(_context(user, org), grant, TARGET) is expected


def test_any_other_resource_is_refused() -> None:
    assert not PageQuarantineReadRule().allows(_context(ADMIN), Grant.REQUEST_APPROVER, object())
