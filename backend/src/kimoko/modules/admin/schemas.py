"""HTTP schemas of `admin` (API_SPECIFICATION.md §8.11, §8.12)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class AuditVerificationOut(BaseModel):
    """Report of a journal chain verification (E2.2b): identifiers and counts only."""

    id: UUID
    chain: Literal["organization", "platform"] = Field(
        description="Chaîne vérifiée : celle de l'organisation active, ou la chaîne `platform`."
    )
    kind: Literal["scheduled", "on_demand"] = Field(
        description="Vérification quotidienne (`audit.verify_chain`) ou demandée."
    )
    state: Literal["pending", "completed"]
    requested_by: UUID | None = Field(description="Membre qui a demandé la vérification.")
    requested_at: datetime
    completed_at: datetime | None
    result: Literal["valid", "broken"] | None = Field(description="`null` tant que `pending`.")
    entries_checked: int | None = Field(description="Entrées valides avant la rupture éventuelle.")
    last_seq: int | None = Field(description="Dernier `seq` valide (0 : chaîne vide).")
    broken_seq: int | None = Field(description="Premier `seq` en rupture, si `broken`.")
    reason: Literal["seq_gap", "prev_hash_mismatch", "entry_hash_mismatch"] | None = Field(
        description="Cause de la rupture, si `broken`."
    )
