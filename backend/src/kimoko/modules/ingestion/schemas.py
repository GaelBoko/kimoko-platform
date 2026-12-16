"""HTTP schemas of `storage` (API_SPECIFICATION.md §9.9; E3.3b)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

ScanStateOut = Literal["pending", "scanning", "clean", "infected", "hash_mismatch", "rejected_type"]


class UploadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    media_type: str = Field(
        min_length=3, max_length=127, description="Type annoncé ; le réel fait foi."
    )
    size_bytes: int = Field(gt=0)
    sha256: str = Field(
        pattern=r"^[0-9a-f]{64}$",
        description="Empreinte SHA-256 du fichier, en hexadécimal minuscule.",
    )
    purpose: Literal["block_file", "import", "consent_proof"]


class PartUrlOut(BaseModel):
    part_number: int
    url: str = Field(description="URL présignée : `PUT` des octets de la part.")


class UploadPlanOut(BaseModel):
    upload_id: UUID
    part_size: int = Field(description="Octets par part, sauf la dernière.")
    parts: list[PartUrlOut]
    expires_at: datetime = Field(
        description="Fin de validité des URL (`parts:refresh` en redonne)."
    )
    upload_expires_at: datetime = Field(description="Fin de la possibilité de reprendre.")


class UploadStateOut(BaseModel):
    upload_id: UUID
    scan_state: ScanStateOut
    file_id: UUID | None = Field(description="Renseigné quand le fichier est vérifié (`clean`).")
    media_type: str


class DownloadLinkOut(BaseModel):
    url: str = Field(
        description="Lien signé de 60 s vers le contenu déchiffré (`/files/content/…`)."
    )
    expires_at: datetime


class RecognisedTextOut(BaseModel):
    engine: str
    engine_version: str
    quality_score: float | None = Field(description="Confiance du moteur (0 à 1), si connue.")
    plain_text: str
    layout_file_id: UUID | None = Field(
        description="Fichier des positions (OCR) ; son lien se demande à `derived-files/…`."
    )


class DerivedFileOut(BaseModel):
    file_id: UUID
    kind: str = Field(description="`thumbnail` ou `light_copy`.")
    media_type: str
    size_bytes: int
    engine: str
    engine_version: str


class BlockTextOut(BaseModel):
    block_id: UUID
    position: int
    type: str
    text: RecognisedTextOut | None = Field(
        description="`null` : pas encore reconnu, ou rien à lire dans ce bloc."
    )
    derivatives: list[DerivedFileOut]


class PageTextOut(BaseModel):
    page_id: UUID
    blocks: list[BlockTextOut]
