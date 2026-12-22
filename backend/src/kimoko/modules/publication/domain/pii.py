"""Local recognisers of personal data for the check `privacy.pii` (E10.3c1; DOMAIN_MODEL.md §9.12,
DB-17). Pure.

Stack of the project: Presidio and spaCy with local recognisers (CLAUDE.md §5). Only the local
recognisers are here: an e-mail address and a valid IBAN are certain (high confidence), a telephone
number is likely (medium). Names of people (NER) come with the language models, not before.

A detection is a type, a confidence and a count: never the text found (DB-17).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

__all__ = ["HIGH_CONFIDENCE", "Detection", "detect"]

HIGH_CONFIDENCE: Final = 0.85  # at or above: `failed`; below: `uncertain` (a person decides)

_EMAIL: Final = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_IBAN: Final = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b")
# International (+ or 00 prefix) and the usual grouped national form (0X XX XX XX XX).
_PHONE: Final = re.compile(r"(?<![\w+])(?:(?:\+|00)\d[\d .()-]{7,}\d|0\d(?:[ .-]?\d{2}){4})(?!\d)")


@dataclass(frozen=True, slots=True)
class Detection:
    entity_type: str
    confidence: float
    count: int


def _valid_iban(candidate: str) -> bool:
    iban = candidate.replace(" ", "")
    if not 15 <= len(iban) <= 34:
        return False
    digits = "".join(str(int(c, 36)) for c in iban[4:] + iban[:4])
    return int(digits) % 97 == 1


def detect(text: str) -> list[Detection]:
    """What `text` holds, by type, most certain first. Empty if nothing."""
    found = [
        ("EMAIL_ADDRESS", 0.95, len(_EMAIL.findall(text))),
        ("IBAN_CODE", 0.95, sum(1 for m in _IBAN.findall(text) if _valid_iban(m))),
        ("PHONE_NUMBER", 0.6, len(_PHONE.findall(text))),
    ]
    return [Detection(kind, confidence, count) for kind, confidence, count in found if count]
