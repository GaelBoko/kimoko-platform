"""HTTP schemas of `documents` (API_SPECIFICATION.md §8.4). Texts here are data of the author."""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

DocumentStateOut = Literal["in_construction", "archived", "sealed"]
VisibilityOut = Literal["org", "restricted"]


class DocumentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=500)
    slug: str | None = Field(
        default=None, description="Lisible, stable après la 1re page archivée ; déduit du titre."
    )
    description: str | None = Field(default=None, max_length=4000)
    is_institutional: bool = Field(
        default=False, description="Fonds institutionnel : archiviste ou administrateur (DOM-04)."
    )
    internal_visibility: VisibilityOut = "org"
    language: str = "fr"
    category: str | None = Field(default=None, max_length=4000)
    doc_type: str | None = Field(default=None, max_length=4000)
    continues_document_id: UUID | None = Field(
        default=None, description="Document « suite », de la même organisation (DOM-02)."
    )


class DocumentPatch(BaseModel):
    """Champs envoyés seulement ; `null` efface description, catégorie, type et suite."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=500)
    slug: str | None = None
    description: str | None = Field(default=None, max_length=4000)
    category: str | None = Field(default=None, max_length=4000)
    doc_type: str | None = Field(default=None, max_length=4000)
    language: str | None = None
    internal_visibility: VisibilityOut | None = None
    continues_document_id: UUID | None = None


class DocumentOut(BaseModel):
    id: UUID
    slug: str
    title: str
    description: str | None
    author_id: UUID
    is_institutional: bool
    state: DocumentStateOut
    internal_visibility: VisibilityOut
    language: str
    category: str | None
    doc_type: str | None
    continues_document_id: UUID | None
    created_at: datetime
    updated_at: datetime


class GuestIn(BaseModel):
    """Un membre actif de l'organisation : `user_id` ou `email`, l'un ou l'autre."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID | None = None
    email: str | None = Field(default=None, min_length=3, max_length=320)


class GuestOut(BaseModel):
    user_id: UUID
    display_name: str
    invited_by: UUID
    invited_at: datetime


class GuestListOut(BaseModel):
    items: list[GuestOut]


class PageCountsOut(BaseModel):
    archived: int = Field(description="Pages archivées ou retirées.")
    drafts: int = Field(description="Brouillons visibles de l'appelant (auteur, invités), sinon 0.")


class DocumentRefOut(BaseModel):
    """Un voisin dans une chaîne de suites (DOM-02) : lisible par le lecteur, sinon absent."""

    id: UUID
    slug: str
    title: str
    state: DocumentStateOut


class DocumentDetailOut(DocumentOut):
    pages: PageCountsOut
    can: dict[str, bool]
    continues: DocumentRefOut | None = Field(
        description="« Suite de » : le prédécesseur, `null` s'il n'est pas lisible."
    )
    followed_by: list[DocumentRefOut] = Field(
        description="« Suivi par » : les documents lisibles qui le continuent, du plus ancien."
    )


class DocumentPageOut(BaseModel):
    items: list[DocumentOut]
    next_cursor: str | None


PageStateOut = Literal["draft", "archived", "withdrawn"]
PrecisionOut = Literal["day", "month", "year", "decade", "undated"]


class PageDateModel(BaseModel):
    """`undated` sans dates ; sinon `start` obligatoire, `end` facultative."""

    model_config = ConfigDict(extra="forbid")

    start: Date | None = None
    end: Date | None = None
    precision: PrecisionOut = "undated"


BlockTypeOut = Literal["text", "image", "pdf", "audio"]
SensitivityOut = Literal[
    "none", "personal_data", "identifiable_person", "community_knowledge", "restricted", "sacred"
]


class BlockIn(BaseModel):
    """`text` : `text_content` (document ProseMirror) ; `image`, `pdf`, `audio` : `file_id`."""

    model_config = ConfigDict(extra="forbid")

    type: BlockTypeOut
    text_content: dict[str, Any] | None = None
    file_id: UUID | None = Field(
        default=None, description="Fichier sain téléversé par l'appelant, du type du bloc."
    )
    caption: str | None = Field(default=None, max_length=2000)
    language: str | None = Field(default=None, description="BCP 47 ; défaut : celle du document.")
    sensitivity: SensitivityOut = "none"
    sacred_archive_requested: bool = False


class BlockPatch(BaseModel):
    """Champs envoyés seulement ; `null` efface la légende."""

    model_config = ConfigDict(extra="forbid")

    text_content: dict[str, Any] | None = None
    file_id: UUID | None = None
    caption: str | None = Field(default=None, max_length=2000)
    language: str | None = None
    sensitivity: SensitivityOut | None = None
    sacred_archive_requested: bool | None = None


class BlockFileOut(BaseModel):
    id: UUID
    media_type: str
    size_bytes: int
    sha256: str


class TrustOut(BaseModel):
    """Statut, origine et validation : toujours ensemble (`<ContentBadges>`)."""

    status: Literal[
        "documented_fact", "interpretation", "hypothesis", "emerging_idea", "experimental_result"
    ]
    origin: Literal["human", "ai", "human_ai"]
    validation_level: Literal["proposed", "under_review", "validated", "contested", "rejected"]
    validated_by: UUID | None
    validated_at: datetime | None


SourceTypeOut = Literal[
    "peer_reviewed",
    "institutional",
    "book",
    "technical_report",
    "testimony",
    "oral_source",
    "personal_document",
]


class SourceIn(BaseModel):
    """Type proposé ; l'URL est conservée, jamais récupérée par le serveur (SEC-12)."""

    model_config = ConfigDict(extra="forbid")

    source_type: SourceTypeOut
    reference_text: str = Field(min_length=1, max_length=4000)
    url: str | None = Field(default=None, max_length=2000, description="`http` ou `https`.")
    csl_json: dict[str, Any] | None = None
    archived_page_id: UUID | None = Field(
        default=None, description="Page archivée de la plateforme, lisible par l'appelant."
    )
    author_identified: bool | None = None
    date_known: bool | None = None


class ArchivedPageOut(BaseModel):
    document_id: UUID
    number: int


class SourceOut(BaseModel):
    id: UUID
    source_type: SourceTypeOut
    type_confirmed: bool
    reference_text: str
    url: str | None
    csl_json: dict[str, Any] | None
    archived_page: ArchivedPageOut | None
    archived_page_hidden: bool = Field(
        description="Source interne non accessible à l'appelant : ni titre ni numéro (SEC-03)."
    )
    author_identified: bool | None
    date_known: bool | None


class BlockSourceOut(SourceOut):
    locator: str | None


class SourceListOut(BaseModel):
    items: list[SourceOut]
    next_cursor: str | None


class BlockSourceIn(BaseModel):
    """Une source existante (`source_id`) ou nouvelle (`source`), l'une ou l'autre."""

    model_config = ConfigDict(extra="forbid")

    source_id: UUID | None = None
    source: SourceIn | None = None
    locator: str | None = Field(default=None, max_length=500)


class SourceTypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: SourceTypeOut


class TrustChangeIn(BaseModel):
    """Au moins un des deux champs ; l'origine n'est jamais modifiable."""

    model_config = ConfigDict(extra="forbid")

    status: (
        Literal[
            "documented_fact",
            "interpretation",
            "hypothesis",
            "emerging_idea",
            "experimental_result",
        ]
        | None
    ) = None
    validation_level: (
        Literal["proposed", "under_review", "validated", "contested", "rejected"] | None
    ) = None
    reason: str = Field(min_length=3, max_length=2000)


class TrustChangeOut(BaseModel):
    block_id: UUID
    trust: TrustOut
    status_change_ids: list[UUID]


class StatusChangeOut(BaseModel):
    id: UUID
    field: Literal["status", "validation_level", "origin"]
    old_value: str | None
    new_value: str
    reason: str = Field(
        description="Raison écrite, ou `content_changed` / `source_removed` après examen."
    )
    changed_by: UUID
    changed_at: datetime


class TrustHistoryOut(BaseModel):
    items: list[StatusChangeOut]


ConsentTypeOut = Literal[
    "image_rights", "personal_data", "community_fpic", "author_rights", "other"
]
ConsentScopeOut = Literal["archive_only", "archive_and_publish", "educational_use"]
SubjectKindOut = Literal["person", "community"]


class ConsentIn(BaseModel):
    """Sur une page (`page_id`) ou sur un bloc (`block_id`), l'un ou l'autre."""

    model_config = ConfigDict(extra="forbid")

    page_id: UUID | None = None
    block_id: UUID | None = None
    subject_kind: SubjectKindOut
    subject_label: str = Field(min_length=1, max_length=500, description="Chiffré en base.")
    consent_type: ConsentTypeOut
    scope: ConsentScopeOut
    proof_file_id: UUID | None = Field(
        default=None, description="Obligatoire pour `community_fpic` ; téléversé par l'appelant."
    )
    given_at: Date | None = None
    expires_at: Date | None = None
    local_contexts_label: str | None = Field(default=None, max_length=200)


class ConsentSummaryOut(BaseModel):
    """Sans nom ni preuve : ce que montre une page."""

    id: UUID
    consent_type: ConsentTypeOut
    scope: ConsentScopeOut
    valid: bool = Field(description="Ni révoqué ni expiré.")


class ConsentOut(ConsentSummaryOut):
    page_id: UUID
    block_id: UUID | None
    subject_kind: SubjectKindOut
    proof_file_id: UUID | None
    declared_by: UUID
    given_at: Date | None
    expires_at: Date | None
    revoked_at: datetime | None
    local_contexts_label: str | None
    created_at: datetime


class ConsentWithSubjectOut(ConsentOut):
    subject_label: str


class ConsentListOut(BaseModel):
    items: list[ConsentWithSubjectOut]


class BlockOut(BaseModel):
    id: UUID
    position: int
    type: BlockTypeOut
    text_content: dict[str, Any] | None
    text_plain: str | None
    file: BlockFileOut | None
    caption: str | None
    language: str
    trust: TrustOut
    sensitivity: SensitivityOut
    sacred_archive_requested: bool
    unsourced: bool = Field(description="Aucune source : afficher « Non sourcé » (R18).")
    sources: list[BlockSourceOut]
    consents: list[ConsentSummaryOut]


class BlockOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_ids: list[UUID] = Field(
        max_length=200, description="Tous les blocs de la page, dans le nouvel ordre."
    )


class BlockOrderOut(BaseModel):
    items: list[BlockOut]


class DownloadUrlOut(BaseModel):
    url: str
    expires_at: datetime


class PageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=500)
    section_label: str | None = Field(default=None, max_length=500)
    date: PageDateModel | None = None
    author_label: str | None = Field(default=None, max_length=500)
    unsourced_accepted: bool = False
    blocks: list[BlockIn] = Field(default_factory=list, max_length=200)


class PagePatch(BaseModel):
    """Champs envoyés seulement ; `null` efface la section, l'auteur affiché et la date."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=500)
    section_label: str | None = Field(default=None, max_length=500)
    date: PageDateModel | None = None
    author_label: str | None = Field(default=None, max_length=500)
    unsourced_accepted: bool | None = None


class PageOut(BaseModel):
    id: UUID
    document_id: UUID
    state: PageStateOut
    number: int | None
    draft_position: int | None = Field(description="Rang parmi les brouillons visibles.")
    title: str
    section_label: str | None
    date: PageDateModel
    author_label: str | None
    unsourced_accepted: bool
    corrects_page_id: UUID | None
    created_at: datetime
    updated_at: datetime


class SignatoryOut(BaseModel):
    id: UUID
    display_name: str
    orcid: str | None


class SealOut(BaseModel):
    sealed_hash: str
    sealed_hash_short: str
    archived_at: datetime
    archived_by: SignatoryOut
    manifest_version: int


class CitationOut(BaseModel):
    text: str
    public_identifier: str | None  # none until the page is published (H-18)


class ErratumIn(BaseModel):
    """Titre absent ou vide : « Erratum — page n », dans la langue de la requête."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=500)


class CorrectedPageOut(BaseModel):
    id: UUID
    number: int


class ErratumRefOut(BaseModel):
    page_id: UUID
    number: int


class PageWithdrawalNoticeOut(BaseModel):
    """Retrait exceptionnel d'une page (H-02)."""

    withdrawn_at: datetime = Field(description="Date du retrait (exécution de la demande).")
    public_notice: str = Field(description="Mention publique affichée à la place de la page.")
    quarantine_read: bool = Field(
        description="Vrai si la personne est l'un des deux approbateurs : le contenu de la page "
        "lui est montré (quarantaine), et la lecture est journalisée."
    )
    content_erased: bool = Field(
        default=False,
        description="Vrai si la clé de la page a été détruite (effacement cryptographique) : "
        "le contenu n'est plus lisible par personne, approbateurs compris.",
    )


class PageDetailOut(PageOut):
    corrects_page: CorrectedPageOut | None = Field(
        description="Page corrigée si la page est un erratum (R3)."
    )
    errata: list[ErratumRefOut] = Field(
        description="Errata archivés de la page, par numéro ; jamais un erratum en construction."
    )
    seal: SealOut | None = Field(description="`null` pour un brouillon.")
    citation: CitationOut | None = Field(description="`null` pour un brouillon.")
    withdrawal: PageWithdrawalNoticeOut | None = Field(
        default=None, description="Mention de retrait d'une page `withdrawn` (H-02), sinon `null`."
    )
    can: dict[str, bool]
    blocks: list[BlockOut] = Field(
        description="Vide pour une page retirée, sauf pour ses deux approbateurs (quarantaine)."
    )
    consents: list[ConsentSummaryOut] = Field(description="Ceux de la page elle-même.")


class PageListOut(BaseModel):
    items: list[PageOut]
    next_cursor: str | None


class DraftOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft_page_ids: list[UUID] = Field(
        max_length=5000, description="Tous les brouillons visibles, dans le nouvel ordre."
    )


class DraftOrderOut(BaseModel):
    items: list[PageOut]
