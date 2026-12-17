from __future__ import annotations

from dataclasses import replace
from datetime import date
from uuid import UUID

from kimoko.modules.archiving.domain.draft_hash import (
    DraftBlock,
    DraftConsent,
    DraftContent,
)
from kimoko.modules.archiving.services.fingerprints import draft_hash


def _id(n: int) -> UUID:
    return UUID(f"0193a1b2-0000-7000-8000-{n:012d}")


BLOCK = DraftBlock(
    _id(10), 1, "text", "fr", None, {"type": "doc", "content": []}, None, "none", False,
    ((_id(20), "p. 3"),),
)  # fmt: skip
CONSENT = DraftConsent(_id(30), None, "person", "image_rights", "archive_only", None, True)
BASE = DraftContent(
    _id(1), _id(2), "Titre", None, date(1960, 1, 1), None, "year", "Auteur", False, None,
    (BLOCK,), (CONSENT,),
)  # fmt: skip


def test_hash_is_a_stable_sha256():
    assert draft_hash(BASE) == draft_hash(replace(BASE))
    assert len(draft_hash(BASE)) == 64


def test_order_of_unordered_collections_does_not_matter():
    other = replace(BASE, consents=(CONSENT, replace(CONSENT, id=_id(31))))
    reverse = replace(other, consents=tuple(reversed(other.consents)))
    assert draft_hash(other) == draft_hash(reverse)


def test_every_sealed_field_changes_the_hash():
    changes = [
        replace(BASE, title="Autre"),
        replace(BASE, author_label=None),
        replace(BASE, date_precision="undated"),
        replace(BASE, unsourced_accepted=True),
        replace(BASE, blocks=(replace(BLOCK, caption="x"),)),
        replace(BASE, blocks=(replace(BLOCK, file_sha256="a" * 64),)),
        replace(BASE, blocks=(replace(BLOCK, source_ids=()),)),
        replace(BASE, blocks=(replace(BLOCK, sensitivity="sacred"),)),
        replace(BASE, blocks=(BLOCK, replace(BLOCK, id=_id(11), position=2))),
        replace(BASE, consents=(replace(CONSENT, valid=False),)),  # revoked after the preview
        replace(BASE, consents=()),
    ]
    hashes = {draft_hash(c) for c in changes}
    assert len(hashes) == len(changes)
    assert draft_hash(BASE) not in hashes


def test_non_ascii_text_is_hashed_as_utf8():
    assert draft_hash(replace(BASE, title="Mémoire é")) != draft_hash(BASE)
