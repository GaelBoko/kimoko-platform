"""Slugs, fields and the rights rule of a document, without a database (E4.2)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

import pytest

from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.etag import check_if_match, etag_of
from kimoko.core.security.permissions import Grant
from kimoko.core.tenancy import ContextKind, TenantContext
from kimoko.modules.documents.domain.documents import (
    slug_candidates,
    slugify,
    validate_fields,
    validate_slug,
)
from kimoko.modules.documents.policies import DocumentRule, DocumentTarget

ORG = UUID("0193a1b2-0000-7000-8000-0000000042a1")
AUTHOR = UUID("0193a1b2-0000-7000-8000-0000000042a2")
OTHER = UUID("0193a1b2-0000-7000-8000-0000000042a3")
GUEST = UUID("0193a1b2-0000-7000-8000-0000000042a4")


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Le marché de 1958 !", "le-marche-de-1958"),
        ("  Œuvres & Récits  ", "uvres-recits"),
        ("???", "document"),
        ("a", "document"),
        ("x" * 200, "x" * 96),
    ],
)
def test_a_title_becomes_a_slug(title: str, slug: str):
    assert slugify(title) == slug


def test_slug_candidates_stay_within_the_limit():
    candidates = slug_candidates("x" * 96, attempts=3)
    assert candidates[0] == "x" * 96
    assert candidates[1].endswith("-2")
    assert all(len(c) <= 96 for c in candidates)


@pytest.mark.parametrize("slug", ["Bad", "a", "é-e", "a b", "x" * 97])
def test_a_bad_slug_is_a_validation_error(slug: str):
    with pytest.raises(KimokoError) as raised:
        validate_slug(slug)
    assert raised.value.code is ErrorCode.VALIDATION_ERROR


def test_fields_are_checked_before_the_database():
    validate_fields(title="Ok", language="fr", internal_visibility="restricted")
    for bad in (
        {"title": ""},
        {"title": "x" * 501},
        {"language": "français"},
        {"internal_visibility": "public"},
        {"description": "x" * 4001},
    ):
        with pytest.raises(KimokoError):
            validate_fields(**bad)


def test_the_etag_follows_the_version_and_if_match_is_strict():
    first = etag_of(AUTHOR, datetime(2026, 12, 6, tzinfo=UTC))
    second = etag_of(AUTHOR, datetime(2026, 12, 7, tzinfo=UTC))
    assert first != second
    check_if_match(first, first)
    with pytest.raises(KimokoError) as missing:
        check_if_match(None, first)
    assert missing.value.code is ErrorCode.PRECONDITION_REQUIRED
    with pytest.raises(KimokoError) as stale:
        check_if_match(second, first)
    assert stale.value.code is ErrorCode.VERSION_CONFLICT
    assert stale.value.extensions == {"server_version": first}


def _context(user: UUID, *roles: str) -> TenantContext:
    return TenantContext(ContextKind.ORGANIZATION, ORG, user, frozenset(roles))


def _target(
    *, state: str = "in_construction", visibility: str = "org", institutional: bool = False
):
    return DocumentTarget(ORG, AUTHOR, institutional, visibility, state, frozenset({GUEST}))


@pytest.mark.parametrize(
    ("user", "grant", "state", "visibility", "expected"),
    [
        (AUTHOR, Grant.OWN_OR_ORG_ARCHIVED, "in_construction", "org", True),
        (OTHER, Grant.OWN_OR_ORG_ARCHIVED, "in_construction", "org", False),  # DOM-12
        (OTHER, Grant.ALL, "in_construction", "org", False),  # archivist, administrator
        (OTHER, Grant.OWN_OR_ORG_ARCHIVED, "archived", "org", True),  # H-21
        (OTHER, Grant.OWN_OR_ORG_ARCHIVED, "archived", "restricted", False),  # SEC-02
        (OTHER, Grant.ALL, "archived", "restricted", True),
        (OTHER, Grant.ALL, "sealed", "restricted", True),
        (GUEST, Grant.INVITED, "in_construction", "restricted", True),
        (OTHER, Grant.INVITED, "archived", "org", False),
        (AUTHOR, Grant.OWN, "sealed", "org", True),
        (OTHER, Grant.OWN, "in_construction", "org", False),
    ],
)
def test_the_read_and_update_decisions(
    user: UUID, grant: Grant, state: str, visibility: str, expected: bool
):
    target = _target(state=state, visibility=visibility)
    assert DocumentRule().allows(_context(user), grant, target) is expected


def test_institutional_update_and_other_organisations():
    rule = DocumentRule()
    assert rule.allows(_context(OTHER), Grant.INSTITUTIONAL, _target(institutional=True))
    assert not rule.allows(_context(OTHER), Grant.INSTITUTIONAL, _target())
    foreign = TenantContext(ContextKind.ORGANIZATION, UUID(int=9), AUTHOR, frozenset())
    assert not rule.allows(foreign, Grant.ALL, _target())
    assert not rule.allows(_context(AUTHOR), Grant.ALL, object())
