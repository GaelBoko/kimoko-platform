"""Pure rules of the member's profile (`PATCH /me`) and of the default organisation (H-29)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from pydantic import ValidationError

from kimoko.modules.identity.domain.default_organization import (
    MembershipSummary,
    default_organization,
)
from kimoko.modules.identity.domain.profile import is_valid_orcid, normalize_display_name
from kimoko.modules.identity.schemas import MeUpdate

MAIN = UUID("0193a1b2-0000-7000-8000-00000000a001")
ORG_B = UUID("0193a1b2-0000-7000-8000-00000000a002")
ORG_C = UUID("0193a1b2-0000-7000-8000-00000000a003")
T0 = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    "value", ["0000-0002-1825-0097", "0000-0001-5109-3700", "0000-0002-1694-233X"]
)
def test_valid_orcid(value: str):
    assert is_valid_orcid(value)


@pytest.mark.parametrize(
    "value",
    ["0000-0002-1825-0098", "0000-0002-1825-009", "0000000218250097", "0000-0002-1694-233x", ""],
)
def test_invalid_orcid(value: str):
    assert not is_valid_orcid(value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("  A.  Mabiala ", "A. Mabiala"), ("Ndona", "Ndona"), ("   ", None), ("x" * 201, None)],
)
def test_display_name_is_normalized(value: str, expected: str | None):
    assert normalize_display_name(value) == expected


def _member(org: UUID, *, main: bool = False, days: int = 0, roles: set[str] | None = None):
    return MembershipSummary(org, main, T0 + timedelta(days=days), frozenset(roles or set()))


def test_default_is_the_oldest_organization_with_a_role_outside_the_main_one():
    memberships = [
        _member(MAIN, main=True, roles={"visitor", "org_admin"}),
        _member(ORG_C, days=2, roles={"author"}),
        _member(ORG_B, days=1, roles={"archivist"}),
    ]
    assert default_organization(memberships) == ORG_B


def test_membership_without_role_is_not_a_default():
    memberships = [_member(MAIN, main=True, roles={"visitor"}), _member(ORG_B, days=1)]
    assert default_organization(memberships) == MAIN


def test_main_organization_otherwise_and_none_without_membership():
    assert default_organization([_member(MAIN, main=True, roles={"visitor"})]) == MAIN
    assert default_organization([]) is None


def test_update_keeps_only_the_fields_sent():
    body = MeUpdate.model_validate({"display_name": "  Ndona  Kiese "})
    assert body.display_name == "Ndona Kiese"
    assert body.model_fields_set == {"display_name"}
    assert MeUpdate.model_validate({"orcid": None}).model_fields_set == {"orcid"}


@pytest.mark.parametrize(
    "body",
    [
        {"display_name": None},
        {"display_name": "   "},
        {"locale": None},
        {"locale": "de"},
        {"orcid": "0000-0002-1825-0098"},
        {"email": "autre@example.org"},
    ],
)
def test_update_refuses_invalid_fields(body: dict[str, object]):
    with pytest.raises(ValidationError):
        MeUpdate.model_validate(body)
