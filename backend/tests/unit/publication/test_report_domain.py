"""The handling of a report, pure part (E12.2b, ADR 0086; H-12)."""

from __future__ import annotations

import pytest

from kimoko.core.errors import KimokoError
from kimoko.core.ids import new_id
from kimoko.core.security.permissions import Grant
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.publication.domain.publication_state import PublicationState
from kimoko.modules.publication.domain.reports import (
    ReportAction,
    ReportTarget,
    require_resolution,
)
from kimoko.modules.publication.policies import PublicationReportRule


@pytest.mark.parametrize(
    ("action", "target"),
    [
        (ReportAction.NONE, None),
        (ReportAction.SUSPEND, PublicationState.SUSPENDED),
        (ReportAction.WITHDRAW, PublicationState.WITHDRAWN),
    ],
)
def test_each_action_names_the_state_of_the_publication(
    action: ReportAction, target: PublicationState | None
) -> None:
    assert action.target is target


def test_the_resolution_is_trimmed_and_holds_10_to_1000_characters() -> None:
    assert require_resolution("  Rien à corriger ici.  ") == "Rien à corriger ici."
    assert require_resolution("x" * 1000) == "x" * 1000
    for refused in ("court", "x" * 1001, " " * 40):
        with pytest.raises(KimokoError) as caught:
            require_resolution(refused)
        assert [error.field for error in caught.value.field_errors] == ["resolution"]


def test_the_queue_of_an_organisation_is_its_administrator_s_alone() -> None:
    org = new_id()
    rule = PublicationReportRule()
    context = TenantContext(
        kind=ContextKind.ORGANIZATION,
        organization_id=org,
        user_id=new_id(),
        roles=frozenset({"org_admin"}),
        mfa=True,
    )

    assert rule.allows(context, Grant.ALL, ReportTarget(org))
    assert not rule.allows(context, Grant.OWN, ReportTarget(org))
    assert not rule.allows(context, Grant.ALL, ReportTarget(new_id()))
    assert not rule.allows(context, Grant.ALL, object())
