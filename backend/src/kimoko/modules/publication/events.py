"""Domain events of `publication` (DOMAIN_MODEL.md §11): identifiers only, never content."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar
from uuid import UUID

from kimoko.core.events import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationRequestSubmitted(DomainEvent):
    """The author sent the request to authorisation (E10.2a, `draft → awaiting_authorization`)."""

    event_type: ClassVar[str] = "PublicationRequestSubmitted"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationRequestCancelled(DomainEvent):
    """The request was given up before any authorisation (E10.2a, `→ cancelled`)."""

    event_type: ClassVar[str] = "PublicationRequestCancelled"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationAuthorized(DomainEvent):
    """A person with the right authorised the publication (E10.3b, `→ authorized → checking`).
    The campaign `run_id` is already open: the handler fills it."""

    event_type: ClassVar[str] = "PublicationAuthorized"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    document_id: UUID
    run_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationRecheckRequested(DomainEvent):
    """A new campaign after a correction (E10.3b, `needs_correction → checking`)."""

    event_type: ClassVar[str] = "PublicationRecheckRequested"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    document_id: UUID
    run_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationReady(DomainEvent):
    """Every blocking rule of the campaign `run_id` is `passed` (INV-11): the request is `ready`,
    the publisher may make its public copy (E11.3b, ADR 0072). Sent by `complete_campaign` and by
    the lifting of a doubt, the two ways into `ready`."""

    event_type: ClassVar[str] = "PublicationReady"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    document_id: UUID
    run_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationPublished(DomainEvent):
    """The public copy of the request is online (E11.3b3, ADR 0072): `pub` and the bucket hold it,
    the request is `published`. Sent by the publisher, in the transaction of the private rows."""

    event_type: ClassVar[str] = "PublicationPublished"
    aggregate_type: ClassVar[str] = "publication"
    aggregate_field: ClassVar[str] = "publication_id"

    publication_id: UUID
    request_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationPageReady(DomainEvent):
    """Every blocking rule of the campaign `run_id` of the future page `page_id` is `passed`
    (INV-11): the publisher may add the page to the publication online (R15, H-03; E11.7a,
    ADR 0079). Sent by the campaign of a future page, in its transaction."""

    event_type: ClassVar[str] = "PublicationPageReady"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    publication_id: UUID
    document_id: UUID
    page_id: UUID
    run_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationPageRecheckRequested(DomainEvent):
    """A person asked a new campaign `run_id` of the blocked future page `page_id` (E11.7c,
    ADR 0081): the handler fills it, then the page follows its outcome like a future page."""

    event_type: ClassVar[str] = "PublicationPageRecheckRequested"
    aggregate_type: ClassVar[str] = "publication_request"
    aggregate_field: ClassVar[str] = "request_id"

    request_id: UUID
    publication_id: UUID
    document_id: UUID
    page_id: UUID
    run_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationWithdrawn(DomainEvent):
    """A member withdrew the publication (E12.1a, H-23): the publisher deletes its public copy
    (`pub`, bucket `public`, cache); the archived pages are not touched. Sent in the transaction
    that moved the state."""

    event_type: ClassVar[str] = "PublicationWithdrawn"
    aggregate_type: ClassVar[str] = "publication"
    aggregate_field: ClassVar[str] = "publication_id"

    publication_id: UUID
    request_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationExpired(DomainEvent):
    """The publication reached its `expires_at` (E12.1a, H-23): same effect as a withdrawal.
    Sent by the daily `publication.expire_due`, in the transaction that moved the state."""

    event_type: ClassVar[str] = "PublicationExpired"
    aggregate_type: ClassVar[str] = "publication"
    aggregate_field: ClassVar[str] = "publication_id"

    publication_id: UUID
    request_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationSuspended(DomainEvent):
    """An administrator suspended the publication (moderation, H-12; E12.1b): the publisher
    deletes its public copy, the private records stay. Sent in the transaction that moved the
    state."""

    event_type: ClassVar[str] = "PublicationSuspended"
    aggregate_type: ClassVar[str] = "publication"
    aggregate_field: ClassVar[str] = "publication_id"

    publication_id: UUID
    request_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationResumed(DomainEvent):
    """An administrator resumed the suspended publication (DOM-11; E12.1b): the publisher makes
    the recorded copy again, the future pages left aside meanwhile are caught up."""

    event_type: ClassVar[str] = "PublicationResumed"
    aggregate_type: ClassVar[str] = "publication"
    aggregate_field: ClassVar[str] = "publication_id"

    publication_id: UUID
    request_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicationUpdated(DomainEvent):
    """A person changed the options of a publication in force (E12.1c2, ADR 0085): the publisher
    updates its public row; `future_pages_on` says the future pages were just turned on (H-03)."""

    event_type: ClassVar[str] = "PublicationUpdated"
    aggregate_type: ClassVar[str] = "publication"
    aggregate_field: ClassVar[str] = "publication_id"

    publication_id: UUID
    request_id: UUID
    document_id: UUID
    future_pages_on: bool
