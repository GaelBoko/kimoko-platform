"""`core.hashing` and the pure part of `core.audit`: catalogue, payload, hash, details, actor."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest

from kimoko.core.audit import (
    ZERO_HASH,
    AuditActor,
    AuditOperation,
    AuditRecord,
    InvalidAuditEntryError,
    chain_id_for,
    check_details,
    entry_hash,
    entry_payload,
    format_instant,
)
from kimoko.core.hashing import NotCanonicalizableError, canonical_json, sha256_hex
from kimoko.core.tenancy import TenantContext

DOMAIN_MODEL = Path(__file__).resolve().parents[4] / "docs" / "DOMAIN_MODEL.md"
ORG = UUID("0193a1b2-0000-7000-8000-0000000007a1")
USER = UUID("0193a1b2-0000-7000-8000-0000000007a2")
INSTANT = datetime(2026, 12, 3, 14, 5, 6, 789, tzinfo=UTC)


def _record(**changes: object) -> AuditRecord:
    values: dict[str, object] = {
        "seq": 1,
        "occurred_at": INSTANT,
        "organization_id": ORG,
        "actor_id": USER,
        "actor_role": "author,visitor",
        "actor_system": None,
        "operation": "ROLE_GRANTED",
        "object_type": "membership",
        "object_id": None,
        "details": {"role": "author"},
    }
    values.update(changes)
    return AuditRecord(**values)  # type: ignore[arg-type]


# --- Catalogue -------------------------------------------------------------------------------


def test_operations_are_the_catalogue_of_domain_model_section_12():
    text = DOMAIN_MODEL.read_text(encoding="utf-8")
    section = text.split("## 12. Opérations journalisées", 1)[1].split("🔷 **DOM-13**", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| ")][1:]  # header
    documented = {
        code
        for row in rows
        if "phase 2" not in row  # `AI_CALL` arrives with the AI layer
        for code in re.findall(r"`([A-Z][A-Z_]+)`", row)
    }
    assert documented == {operation.value for operation in AuditOperation}


# --- Canonical JSON --------------------------------------------------------------------------


def test_canonical_json_sorts_keys_and_drops_whitespace():
    assert (
        canonical_json({"b": 1, "a": ["é", True, None]}) == '{"a":["é",true,null],"b":1}'.encode()
    )


@pytest.mark.parametrize("value", [1.5, 2**53, -(2**53), b"x", {1: "a"}, {"a": object()}])
def test_canonical_json_refuses_floats_unsafe_integers_and_other_types(value: object):
    with pytest.raises(NotCanonicalizableError):
        canonical_json(value)  # type: ignore[arg-type]


def test_sha256_hex_is_lowercase_hexadecimal():
    assert sha256_hex(b"") == hashlib.sha256(b"").hexdigest()


# --- Hash of an entry ------------------------------------------------------------------------


def test_entry_hash_is_sha256_of_prev_hash_then_canonical_payload():
    expected_payload = (
        '{"actor_id":"0193a1b2-0000-7000-8000-0000000007a2","actor_role":"author,visitor",'
        '"actor_system":null,"details":{"role":"author"},"object_id":null,'
        '"object_type":"membership","occurred_at":"2026-12-03T14:05:06.000789Z",'
        '"operation":"ROLE_GRANTED","organization_id":"0193a1b2-0000-7000-8000-0000000007a1",'
        '"seq":1}'
    )
    assert canonical_json(entry_payload(_record())) == expected_payload.encode()
    expected = hashlib.sha256((ZERO_HASH + expected_payload).encode()).hexdigest()
    assert entry_hash(ZERO_HASH, _record()) == expected


@pytest.mark.parametrize(
    "change",
    [
        {"seq": 2},
        {"occurred_at": INSTANT + timedelta(microseconds=1)},
        {"organization_id": None},
        {"actor_id": None},
        {"actor_role": "author"},
        {"actor_system": "system:publisher"},
        {"operation": "ROLE_REVOKED"},
        {"object_type": "invitation"},
        {"object_id": USER},
        {"details": {"role": "archivist"}},
    ],
)
def test_every_hashed_field_changes_the_hash(change: dict[str, object]):
    assert entry_hash(ZERO_HASH, _record(**change)) != entry_hash(ZERO_HASH, _record())


def test_prev_hash_changes_the_hash():
    assert entry_hash("1" * 64, _record()) != entry_hash(ZERO_HASH, _record())


def test_instants_are_utc_with_microseconds():
    paris = timezone(timedelta(hours=1))
    assert (
        format_instant(datetime(2026, 12, 3, 15, 0, tzinfo=paris)) == "2026-12-03T14:00:00.000000Z"
    )
    with pytest.raises(InvalidAuditEntryError):
        format_instant(datetime(2026, 12, 3))  # noqa: DTZ001 - naive on purpose


def test_chain_of_an_organisation_and_of_the_platform():
    assert chain_id_for(ORG) == f"org:{ORG}"
    assert chain_id_for(None) == "platform"


# --- Details: identifiers and codes only (SECURITY_MODEL.md §11) -----------------------------


def test_identifiers_codes_and_states_are_accepted():
    check_details({"roles": ["author"], "membership_id": str(USER), "fields": ["locale"], "n": 2})


@pytest.mark.parametrize(
    "details",
    [
        {"title": "x"},
        {"email": "x@example.org"},
        {"contact_email": "x"},
        {"display_name": "x"},
        {"nested": {"text": "x"}},
        {"items": [{"content": "x"}]},
        {"Role": "author"},  # snake_case keys only
        {"ratio": 0.5},
        {"ids": ["x" * 64] * 80},  # too large for identifiers and codes
    ],
)
def test_content_personal_data_and_floats_are_refused(details: dict[str, object]):
    with pytest.raises((InvalidAuditEntryError, NotCanonicalizableError)):
        check_details(details)  # type: ignore[arg-type]


# --- Actor -----------------------------------------------------------------------------------


def test_actor_of_a_member_context_keeps_its_sorted_roles():
    context = TenantContext.for_member(ORG, USER, ["visitor", "author"], mfa=False)
    actor = AuditActor.of(context)
    assert (actor.user_id, actor.system, actor.role) == (USER, None, "author,visitor")


def test_actor_of_a_system_context_has_no_role():
    actor = AuditActor.of(TenantContext.for_system(ORG, "system:publisher"))
    assert (actor.user_id, actor.system, actor.role) == (None, "system:publisher", None)


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"user_id": USER, "system": "system:publisher"},
        {"system": "publisher"},
        {"system": "system:publisher", "roles": frozenset({"author"})},
    ],
)
def test_an_actor_is_a_user_or_a_named_system_actor(kwargs: dict[str, object]):
    with pytest.raises(InvalidAuditEntryError):
        AuditActor(**kwargs)  # type: ignore[arg-type]
