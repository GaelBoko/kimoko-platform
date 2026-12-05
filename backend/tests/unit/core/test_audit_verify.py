"""`verify_chain` (pure, E2.2a): a valid chain passes, every alteration names its `seq` (INV-6)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kimoko.core.audit import (
    ZERO_HASH,
    AuditRecord,
    ChainBreak,
    ChainVerification,
    StoredEntry,
    chain_id_for,
    entry_hash,
    verify_chain,
)

ORG = UUID("0193a1b2-0000-7000-8000-0000000009a1")
USER = UUID("0193a1b2-0000-7000-8000-0000000009a2")
CHAIN = chain_id_for(ORG)
START = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)


def _chain(length: int) -> list[StoredEntry]:
    entries = []
    prev = ZERO_HASH
    for seq in range(1, length + 1):
        record = AuditRecord(
            seq=seq,
            occurred_at=START + timedelta(seconds=seq),
            organization_id=ORG,
            actor_id=USER,
            actor_role="org_admin",
            actor_system=None,
            operation="ROLE_GRANTED",
            object_type="membership",
            object_id=None,
            details={"role": "author", "n": seq},
        )
        digest = entry_hash(prev, record)
        entries.append(StoredEntry(record=record, prev_hash=prev, entry_hash=digest))
        prev = digest
    return entries


def _broken(result: ChainVerification, seq: int, reason: ChainBreak) -> None:
    assert not result.valid
    assert (result.broken_seq, result.reason) == (seq, reason)
    assert result.entries_checked == result.last_seq == seq - 1


def test_an_empty_chain_is_valid():
    result = verify_chain(CHAIN, [])
    assert result.valid
    assert (result.entries_checked, result.last_seq, result.last_hash) == (0, 0, ZERO_HASH)
    assert result.details() == {"result": "valid", "entries_checked": 0, "last_seq": 0}


def test_a_valid_chain_ends_on_its_last_hash():
    entries = _chain(5)
    result = verify_chain(CHAIN, entries)
    assert result.valid
    assert (result.entries_checked, result.last_seq) == (5, 5)
    assert result.last_hash == entries[-1].entry_hash


def test_a_modified_field_breaks_its_own_entry():
    entries = _chain(5)
    altered = replace(entries[2].record, details={"role": "org_admin", "n": 3})
    entries[2] = replace(entries[2], record=altered)
    _broken(verify_chain(CHAIN, entries), 3, ChainBreak.ENTRY_HASH_MISMATCH)


def test_a_modified_entry_with_its_hash_recomputed_breaks_the_next_one():
    entries = _chain(5)
    altered = replace(entries[2].record, actor_role="author")
    entries[2] = replace(
        entries[2], record=altered, entry_hash=entry_hash(entries[2].prev_hash, altered)
    )
    _broken(verify_chain(CHAIN, entries), 4, ChainBreak.PREV_HASH_MISMATCH)


def test_a_removed_entry_is_a_gap_at_the_missing_seq():
    entries = _chain(5)
    del entries[1]
    _broken(verify_chain(CHAIN, entries), 2, ChainBreak.SEQ_GAP)


def test_a_chain_that_does_not_start_at_one_is_a_gap():
    _broken(verify_chain(CHAIN, _chain(3)[1:]), 1, ChainBreak.SEQ_GAP)


def test_the_first_entry_must_follow_the_zero_hash():
    entries = _chain(2)
    record = entries[0].record
    fake_prev = "f" * 64
    entries[0] = StoredEntry(record, fake_prev, entry_hash(fake_prev, record))
    _broken(verify_chain(CHAIN, entries), 1, ChainBreak.PREV_HASH_MISMATCH)


def test_broken_details_carry_codes_only():
    entries = _chain(3)
    del entries[2]
    entries.append(_chain(4)[3])
    assert verify_chain(CHAIN, entries).details() == {
        "result": "broken",
        "entries_checked": 2,
        "last_seq": 2,
        "broken_seq": 3,
        "reason": "seq_gap",
    }


def test_verification_stops_at_the_first_break():
    entries = _chain(6)
    entries[1] = replace(entries[1], entry_hash="0" * 64)
    entries[4] = replace(entries[4], entry_hash="0" * 64)
    _broken(verify_chain(CHAIN, entries), 2, ChainBreak.ENTRY_HASH_MISMATCH)


@given(
    length=st.integers(min_value=1, max_value=12),
    data=st.data(),
)
def test_any_single_alteration_is_detected_at_or_after_the_altered_seq(length, data):
    entries = _chain(length)
    index = data.draw(st.integers(min_value=0, max_value=length - 1))
    kind = data.draw(st.sampled_from(["field", "rehash", "delete", "swap_hash"]))
    target = entries[index]
    if kind == "field":
        entries[index] = replace(target, record=replace(target.record, operation="ROLE_REVOKED"))
    elif kind == "rehash":
        record = replace(target.record, object_type="invitation")
        entries[index] = replace(
            target, record=record, entry_hash=entry_hash(target.prev_hash, record)
        )
    elif kind == "delete":
        del entries[index]
    else:
        entries[index] = replace(target, entry_hash="a" * 64)
    result = verify_chain(CHAIN, entries)
    tail_rehash = kind == "rehash" and index == length - 1
    tail_delete = kind == "delete" and index == length - 1
    if tail_rehash or tail_delete:
        # A recomputed or removed last entry needs the anchoring of phase 2 (H-17).
        assert result.valid
    else:
        assert not result.valid
        assert result.broken_seq is not None
        assert result.broken_seq in (index + 1, index + 2)


@pytest.mark.parametrize("reason", list(ChainBreak))
def test_reasons_are_snake_case_codes(reason):
    assert reason.value == reason.value.lower()
