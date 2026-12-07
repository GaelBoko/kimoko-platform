"""Who may take a transition of validation (E4.5b, DOM-08)."""

from __future__ import annotations

from kimoko.modules.provenance.api import roles_allowed
from kimoko.modules.provenance.domain.trust import TransitionRule

RULES = [TransitionRule("author", False), TransitionRule("archivist", False)]


def test_the_author_role_counts_on_own_documents_only():
    assert roles_allowed(RULES, is_author=True, sourced=False) == {"author", "archivist"}
    assert roles_allowed(RULES, is_author=False, sourced=False) == {"archivist"}


def test_a_rule_may_require_a_source():
    rules = [TransitionRule("archivist", True)]
    assert roles_allowed(rules, is_author=False, sourced=False) == frozenset()
    assert roles_allowed(rules, is_author=False, sourced=True) == {"archivist"}


def test_no_rule_no_role():
    assert roles_allowed([], is_author=True, sourced=True) == frozenset()
