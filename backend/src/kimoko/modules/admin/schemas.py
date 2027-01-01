"""HTTP schemas of `admin` (API_SPECIFICATION.md §8.11, §8.12)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints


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


class AuditEntryOut(BaseModel):
    """One entry of the journal (E13.1a): identifiers, codes and states, never a content."""

    id: UUID
    seq: int = Field(description="Rang dans la chaîne de l'organisation, sans trou.")
    occurred_at: datetime
    operation: str = Field(description="Opération du catalogue (`PAGE_ARCHIVED`…).")
    object_type: str
    object_id: UUID | None
    actor_id: UUID | None = Field(description="Membre qui a agi ; `null` pour un acteur système.")
    actor_role: str | None = Field(description="Rôles exercés, séparés par des virgules.")
    actor_system: str | None = Field(description="Acteur système (`system:…`).")
    details: dict[str, JsonValue] = Field(
        description="Identifiants, codes et états propres à l'opération ; jamais de contenu "
        "documentaire ni de donnée personnelle."
    )


class AuditJournalOut(BaseModel):
    items: list[AuditEntryOut]
    next_cursor: str | None = None


_Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
_Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class ProcessingActivityIn(BaseModel):
    """Un traitement de données personnelles de l'organisation (une ligne par `name`)."""

    model_config = ConfigDict(extra="forbid")

    name: _Name = Field(description="Nom du traitement, unique dans le registre.")
    purpose: _Text = Field(description="Finalité.")
    legal_basis: _Text = Field(description="Base légale.")
    data_categories: list[_Category] = Field(
        min_length=1, max_length=30, description="Catégories de données traitées."
    )
    retention: _Text = Field(description="Durée de conservation.")


class ProcessingRegisterIn(BaseModel):
    """Le registre complet : il remplace l'existant (ajout, modification, suppression)."""

    model_config = ConfigDict(extra="forbid")

    items: list[ProcessingActivityIn] = Field(max_length=200)


class ProcessingActivityOut(ProcessingActivityIn):
    id: UUID
    updated_at: datetime
    updated_by: UUID | None


class ProcessingRegisterOut(BaseModel):
    items: list[ProcessingActivityOut]


class _OrganizationCounts(BaseModel):
    organization_id: UUID
    slug: str
    name: str
    is_canary: bool = Field(
        description="Organisation canari (ADR 0082) : comptée comme les autres, à écarter des "
        "critères du pilote."
    )


class OrganizationAnomaliesOut(_OrganizationCounts):
    """Counts of one organisation over the window (E13.5b): integers only, never a content."""

    checks_failed: int = Field(description="Résultats de contrôle `failed` dans la fenêtre.")
    checks_uncertain: int = Field(description="Résultats de contrôle `uncertain` (INV-11).")
    reports_open: int = Field(description="Signalements publics non traités (toutes dates).")
    fixity_failures: int = Field(description="Contrôles d'intégrité en échec dans la fenêtre.")


class PlatformAnomaliesOut(BaseModel):
    since: datetime = Field(description="Début de la fenêtre (défaut : 30 jours).")
    items: list[OrganizationAnomaliesOut]


class OrganizationMetricsOut(_OrganizationCounts):
    """Pilot criteria of one organisation (E13.5b): integers only."""

    archived_pages: int = Field(description="Pages archivées.")
    active_members: int = Field(description="Adhésions non révoquées de comptes non désactivés.")


class PlatformMetricsOut(BaseModel):
    items: list[OrganizationMetricsOut]


class FixityCheckOut(BaseModel):
    """One integrity check of one file on one copy: identifiers, date and outcome, no content."""

    id: UUID
    file_object_id: UUID
    copy_location: Literal["primary", "replica", "offsite"]
    checked_at: datetime
    outcome: Literal["ok", "mismatch", "missing", "unreadable", "error"] = Field(
        description="Seul `ok` est un succès : `error` n'est ni un succès ni un verdict (INV-11)."
    )


class FixityCopyCoverageOut(BaseModel):
    copy_location: Literal["primary", "replica", "offsite"]
    checked_files: int = Field(description="Fichiers d'archive vérifiés sur cette copie.")
    failed_files: int = Field(description="Fichiers dont une vérification n'a pas réussi.")
    last_checked_at: datetime | None


class FixityCoverageOut(BaseModel):
    window_days: int = Field(description="Fenêtre de couverture, en jours (30).")
    archive_files: int = Field(description="Fichiers du bucket `archive` de l'organisation.")
    copies: list[FixityCopyCoverageOut]


class FixityReportOut(BaseModel):
    items: list[FixityCheckOut]
    next_cursor: str | None = None
    coverage: FixityCoverageOut
