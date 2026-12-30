"""HTTP schemas of the publication requests (API_SPECIFICATION.md §9.6, E10.2b)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

from kimoko.modules.publication.domain.reports import ReportReason

__all__ = [
    "PublicationRequestIn",
    "PublicationRequestListOut",
    "PublicationRequestOut",
    "PublicationRequestPatch",
    "PublicationScopeItemModel",
]

_NOT_NULL = ("public_title", "download_terms", "include_future_pages")


class PublicationScopeItemModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["document", "page", "block"]
    page_id: UUID | None = None
    block_id: UUID | None = None
    excluded: bool = False


class PublicationRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID
    scope: Annotated[list[PublicationScopeItemModel], Field(min_length=1, max_length=5000)]
    include_future_pages: bool = True
    public_title: str
    public_description: str | None = None
    license: str | None = None
    download_terms: str = "view_only"
    expires_at: datetime | None = None


class PublicationRequestPatch(BaseModel):
    """Fields sent only. `scope`, when present, replaces the whole scope."""

    model_config = ConfigDict(extra="forbid")

    scope: (
        Annotated[list[PublicationScopeItemModel], Field(min_length=1, max_length=5000)] | None
    ) = None
    include_future_pages: bool | None = None
    public_title: str | None = None
    public_description: str | None = None
    license: str | None = None
    download_terms: str | None = None
    expires_at: datetime | None = None

    @field_validator(*_NOT_NULL, mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("null is not allowed")
        return value

    @field_validator("scope", mode="before")
    @classmethod
    def _scope_not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("null is not allowed")
        return value


class PublicationResolvedPageOut(BaseModel):
    page_id: UUID
    number: int
    blocks: Literal["all"] | list[UUID]


class PublicationResolvedScopeOut(BaseModel):
    pages: list[PublicationResolvedPageOut]
    excluded_pages: list[int]
    future_pages_included: bool


class PublicationWarningOut(BaseModel):
    code: str
    count: int


class PublicationScopeErrorOut(BaseModel):
    code: str


class PublicationRequestCan(BaseModel):
    update: bool
    submit: bool
    cancel: bool
    authorize: bool
    recheck: bool


class PublicationAuthorizeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    declaration_version: str
    declaration_accepted: bool


class PublicationAuthorizedOut(BaseModel):
    id: UUID
    state: str
    check_run_id: UUID


class PublicationCheckOverrideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str  # 10 to 1000 characters once trimmed (`422 VALIDATION_ERROR`, field `reason`)


class PublicationCheckOverrideOut(BaseModel):
    id: UUID
    overridden: bool
    overridden_by: UUID
    overridden_at: datetime
    reason: str
    request_id: UUID
    request_state: str
    page_id: UUID | None = None  # a result of the campaign of a future page (E11.7c)
    page_ready: bool = False  # that page now goes to the publisher


class PublicationWithdrawIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str  # 10 to 1000 characters once trimmed (`422 VALIDATION_ERROR`, field `reason`)


class PublicationSuspendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str  # 10 to 1000 characters once trimmed (`422 VALIDATION_ERROR`, field `reason`)


class PublicationUpdateIn(BaseModel):
    """Fields sent only (E12.1c2). `expires_at: null` removes the end date; `null` is refused for
    the two others. At least one field (`422 VALIDATION_ERROR`, `EMPTY`)."""

    model_config = ConfigDict(extra="forbid")

    expires_at: datetime | None = None
    download_terms: Literal["view_only", "download_allowed"] | None = None
    include_future_pages: bool | None = None

    @field_validator("download_terms", "include_future_pages", mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("null is not allowed")
        return value


_PublicationStateValue = Literal["published", "suspended", "withdrawn", "expired"]


class PublicationStateOut(BaseModel):
    """A publication after a change of state (E12.1): the public copy follows asynchronously."""

    id: UUID
    request_id: UUID
    state: _PublicationStateValue
    ended_at: datetime | None


class PlatformPublicationOut(BaseModel):
    """A publication in force found by the operator (E13.5c, API-11): no document, no title."""

    id: UUID
    org: str = Field(description="Slug de l'organisation.")
    slug: str = Field(description="Slug public de la publication.")
    state: Literal["published", "suspended"]


class PublicationSummaryOut(BaseModel):
    """A publication in a list (E12.1c1). The options are those of its request."""

    id: UUID
    request_id: UUID
    document_id: UUID
    state: _PublicationStateValue
    public_title: str
    public_slug: str
    published_at: datetime
    ended_at: datetime | None
    expires_at: datetime | None
    public_url: str | None = Field(description="Portail, seulement si `published`.")


class PublicationListOut(BaseModel):
    items: list[PublicationSummaryOut]
    next_cursor: str | None


class PublicationPageOut(BaseModel):
    page_id: UUID
    number: int
    is_full_page: bool
    published_at: datetime
    withdrawn_at: datetime | None


class PublicationCan(BaseModel):
    update: bool
    withdraw: bool
    suspend: bool
    resume: bool


class PublicationOut(PublicationSummaryOut):
    """A publication, its options, its pages and what the caller may do (E12.1c1)."""

    license: str | None
    download_terms: Literal["view_only", "download_allowed"]
    include_future_pages: bool
    pages: list[PublicationPageOut]
    can: PublicationCan


class PublicationHistoryEntryOut(BaseModel):
    """An entry of the history (R17). `details.reason` only for who may authorise."""

    id: UUID
    event: str
    actor_id: UUID | None
    occurred_at: datetime
    details: dict[str, JsonValue]


class PublicationHistoryOut(BaseModel):
    items: list[PublicationHistoryEntryOut]
    next_cursor: str | None


class PublicationReportOut(BaseModel):
    """A report of the queue (E12.2b). The message is the visitor's, as written (DB-13); the
    contact is never given (sealed, then erased once handled, SEC-16)."""

    id: UUID
    publication_id: UUID
    page_number: int | None
    reason: ReportReason
    message: str | None
    created_at: datetime
    handled_at: datetime | None
    handled_by: UUID | None
    resolution: str | None


class PublicationReportListOut(BaseModel):
    items: list[PublicationReportOut]
    next_cursor: str | None


class PublicationReportResolveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution: str  # 10 to 1000 characters once trimmed; the reason of `suspend` or `withdraw`
    action: Literal["none", "suspend", "withdraw"]


class PublicationReportResolvedOut(BaseModel):
    id: UUID
    publication_id: UUID
    action: Literal["none", "suspend", "withdraw"]
    handled_at: datetime
    handled_by: UUID
    publication_state: _PublicationStateValue | None  # after the action; null for `none`


class PublicationPageRecheckOut(BaseModel):
    request_id: UUID
    page_id: UUID
    check_run_id: UUID
    state: str  # `checking`


class PublicationPolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parameters: dict[str, object] = {}  # replaces the former ones; only those the rule reads
    is_active: bool | None = None  # unchanged if absent; a blocking rule stays active


class PublicationPolicyOut(BaseModel):
    code: str
    name: str
    family: str
    severity: str
    rejects_definitively: bool
    is_active: bool
    parameters: dict[str, object]
    source: str  # `global` or `organization`
    version: int
    global_version: int
    can_disable: bool  # a non-blocking rule that is on


class PublicationPolicyListOut(BaseModel):
    items: list[PublicationPolicyOut]


class PublicationCheckTargetOut(BaseModel):
    type: str
    number: int | None = None  # a page
    page_number: int | None = None  # a block
    block_position: int | None = None


class PublicationCheckResultOut(BaseModel):
    id: UUID
    policy_code: str
    policy_version: int
    severity: str
    target: PublicationCheckTargetOut
    outcome: str
    details: dict[str, object]
    overridable: bool
    overridden: bool


class PublicationCheckRunOut(BaseModel):
    id: UUID
    started_at: datetime
    finished_at: datetime | None
    engine_version: str
    ready: bool
    results: list[PublicationCheckResultOut]


class PublicationFuturePageOut(BaseModel):
    page_id: UUID
    number: int | None
    state: str  # `checking`, `blocked`, `ready`, `published` (E11.7c, ADR 0081)
    last_check_run: PublicationCheckRunOut
    can_recheck: bool  # the caller may ask a new campaign of this blocked page


class PublicationRequestOut(BaseModel):
    id: UUID
    document_id: UUID
    state: str
    requested_at: datetime
    updated_at: datetime
    public_title: str
    public_description: str | None
    license: str | None
    download_terms: str
    expires_at: datetime | None
    include_future_pages: bool
    scope: list[PublicationScopeItemModel]
    resolved_scope: PublicationResolvedScopeOut | None
    scope_error: PublicationScopeErrorOut | None
    warnings: list[PublicationWarningOut]
    last_check_run: PublicationCheckRunOut | None
    # E11.7c; optional in the contract so that older clients keep reading the request.
    future_pages: list[PublicationFuturePageOut] = Field(default_factory=list)
    can: PublicationRequestCan


class PublicationRequestSummaryOut(BaseModel):
    id: UUID
    document_id: UUID
    state: str
    requested_at: datetime
    updated_at: datetime
    public_title: str


class PublicationRequestListOut(BaseModel):
    items: list[PublicationRequestSummaryOut]
    next_cursor: str | None
