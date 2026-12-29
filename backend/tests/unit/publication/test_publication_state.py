"""State machine of a publication and the rules of `publication.withdraw` (E12.1a) and
`publication.suspend` (E12.1b; DOMAIN_MODEL.md §6.5, §9.15)."""

from __future__ import annotations

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.ids import new_id
from kimoko.core.security.permissions import Grant
from kimoko.core.tenancy import TenantContext
from kimoko.modules.documents.api import DocumentTarget
from kimoko.modules.publication.domain.moderation import PlatformPublicationTarget
from kimoko.modules.publication.domain.publication_state import (
    ENDED_STATES,
    LIVE_STATES,
    PublicationState,
    can_move,
    is_public,
    require_live,
    require_move,
)
from kimoko.modules.publication.domain.request_state import RequestState
from kimoko.modules.publication.policies import PublicationSuspendRule, PublicationWithdrawRule

S = PublicationState
ALLOWED = {
    (S.PUBLISHED, S.SUSPENDED),
    (S.PUBLISHED, S.WITHDRAWN),
    (S.PUBLISHED, S.EXPIRED),
    (S.SUSPENDED, S.PUBLISHED),
    (S.SUSPENDED, S.WITHDRAWN),
}


@pytest.mark.parametrize("source", list(S))
@pytest.mark.parametrize("target", list(S))
def test_the_moves_are_exactly_the_documented_ones(source: S, target: S):
    assert can_move(source, target) == ((source, target) in ALLOWED)


def test_a_refused_move_is_a_409_naming_both_states():
    require_move(S.SUSPENDED, S.WITHDRAWN)
    with pytest.raises(KimokoError) as raised:
        require_move(S.WITHDRAWN, S.PUBLISHED)
    assert raised.value.code is ErrorCode.PUBLICATION_INVALID_TRANSITION
    assert raised.value.status == 409
    assert raised.value.extensions == {"from": "withdrawn", "to": "published"}
    with pytest.raises(KimokoError):
        require_move(S.SUSPENDED, S.EXPIRED)  # a suspended publication does not expire


def test_ended_states_are_terminal_and_only_published_is_public():
    assert {S.WITHDRAWN, S.EXPIRED} == ENDED_STATES
    for state in ENDED_STATES:
        assert not any(can_move(state, target) for target in S)
    assert [s for s in S if is_public(s)] == [S.PUBLISHED]


def test_the_values_are_those_of_the_request_from_published_on():
    for state in S:
        assert RequestState(state.value).value == state.value


ORG = new_id()
AUTHOR = new_id()
OTHER = new_id()


def _target(org=ORG, author=AUTHOR) -> DocumentTarget:
    return DocumentTarget(
        organization_id=org,
        author_id=author,
        is_institutional=False,
        internal_visibility="org",
        state="archived",
        guest_ids=frozenset(),
    )


def _member(user=AUTHOR, org=ORG) -> TenantContext:
    return TenantContext.for_member(org, user, ["author"], mfa=True)


def test_withdraw_rule_own_is_the_author_alone():
    rule = PublicationWithdrawRule()
    assert rule.allows(_member(), Grant.OWN, _target())
    assert not rule.allows(_member(OTHER), Grant.OWN, _target())


def test_withdraw_rule_all_covers_the_organisation_only():
    rule = PublicationWithdrawRule()
    assert rule.allows(_member(OTHER), Grant.ALL, _target())
    assert not rule.allows(_member(OTHER, new_id()), Grant.ALL, _target())
    assert not rule.allows(_member(), Grant.INSTITUTIONAL, _target())


def test_withdraw_rule_refuses_outside_an_organisation_and_other_resources():
    rule = PublicationWithdrawRule()
    platform = TenantContext.for_platform(AUTHOR, ["platform_operator"], mfa=True)
    system = TenantContext.for_system(ORG, "system:publisher")
    assert not rule.allows(platform, Grant.ALL, _target())
    assert not rule.allows(system, Grant.ALL, _target())
    assert not rule.allows(_member(), Grant.ALL, object())
    assert rule.read_permission is not None  # a refusal is a 404


def test_suspend_rule_is_the_administrator_of_the_organisation_alone():
    rule = PublicationSuspendRule()
    admin = TenantContext.for_member(ORG, OTHER, ["org_admin"], mfa=True)
    assert rule.allows(admin, Grant.ALL, _target())
    assert not rule.allows(_member(), Grant.OWN, _target())  # not the author, even of the document
    assert not rule.allows(
        TenantContext.for_member(new_id(), OTHER, ["org_admin"], mfa=True), Grant.ALL, _target()
    )
    platform = TenantContext.for_platform(AUTHOR, ["platform_operator"], mfa=True)
    assert not rule.allows(platform, Grant.ALL, _target())  # a document: never from the platform
    assert not rule.allows(admin, Grant.ALL, object())
    assert rule.read_permission is not None  # a refusal is a 404


def test_suspend_rule_lets_the_operator_moderate_from_the_platform_only():
    """E13.5c (API-11, ADR 0095): grant `all` on a located publication, platform context only."""
    rule = PublicationSuspendRule()
    located = PlatformPublicationTarget(new_id(), ORG, PublicationState.PUBLISHED)
    platform = TenantContext.for_platform(AUTHOR, ["platform_operator"], mfa=True)
    assert rule.allows(platform, Grant.ALL, located)
    assert not rule.allows(platform, Grant.AGGREGATE, located)
    admin = TenantContext.for_member(ORG, OTHER, ["org_admin"], mfa=True)
    assert not rule.allows(admin, Grant.ALL, located)  # the organisation goes through its document


@pytest.mark.parametrize("state", list(PublicationState))
def test_only_a_publication_in_force_has_its_options_changed(state: PublicationState):
    """E12.1c2: `published` and `suspended` change; an ended publication is refused (409)."""
    if state in (PublicationState.PUBLISHED, PublicationState.SUSPENDED):
        assert state in LIVE_STATES
        require_live(state)
        return
    with pytest.raises(KimokoError) as refused:
        require_live(state)
    assert refused.value.code is ErrorCode.PUBLICATION_INVALID_TRANSITION
    assert refused.value.extensions == {"from": state.value, "to": state.value}
