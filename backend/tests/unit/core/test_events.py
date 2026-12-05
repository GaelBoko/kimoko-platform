"""`core.events` without a database: declaration, registry, payload (E2.3a; DOMAIN_MODEL §11)."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass
from typing import ClassVar
from uuid import UUID

import pytest

from kimoko.core.events import (
    DomainEvent,
    InvalidEventError,
    Subscription,
    event_class,
    event_types,
    subscribe,
    subscriptions_for,
    unsubscribe_all,
)

PAGE = UUID("0193a1b2-0000-7000-8000-000000000ca1")
DOCUMENT = UUID("0193a1b2-0000-7000-8000-000000000ca2")


@dataclass(frozen=True, kw_only=True, slots=True)
class SampleArchived(DomainEvent):
    event_type: ClassVar[str] = "SampleArchived"
    aggregate_type: ClassVar[str] = "page"
    aggregate_field: ClassVar[str] = "page_id"

    page_id: UUID
    document_id: UUID
    number: int
    is_erratum: bool
    page_ids: tuple[UUID, ...] = ()
    reason_code: str | None = None


def _event(**changes: object) -> SampleArchived:
    values: dict[str, object] = {
        "page_id": PAGE,
        "document_id": DOCUMENT,
        "number": 3,
        "is_erratum": False,
    }
    values.update(changes)
    return SampleArchived(**values)  # type: ignore[arg-type]


def test_a_declared_event_is_registered_under_its_type():
    assert event_class("SampleArchived") is SampleArchived
    assert event_types()["SampleArchived"] is SampleArchived
    assert SampleArchived.version == 1


def test_an_unknown_type_is_refused():
    with pytest.raises(InvalidEventError, match="unknown event_type"):
        event_class("NeverDeclared")


def test_events_are_immutable():
    with pytest.raises(FrozenInstanceError):
        _event().number = 4  # type: ignore[misc]


def test_payload_holds_the_specific_fields_as_json_values():
    event = _event(page_ids=(PAGE, DOCUMENT), reason_code="legal")
    assert event.aggregate_id == PAGE
    assert event.payload() == {
        "page_id": str(PAGE),
        "document_id": str(DOCUMENT),
        "number": 3,
        "is_erratum": False,
        "page_ids": [str(PAGE), str(DOCUMENT)],
        "reason_code": "legal",
    }


def test_an_event_is_rebuilt_from_its_payload():
    event = _event(page_ids=(PAGE, DOCUMENT), reason_code="typo")
    assert SampleArchived.from_payload(event.payload()) == event
    assert SampleArchived.from_payload(_event().payload()) == _event()


@pytest.mark.parametrize(
    "change",
    [
        {"page_id": "not-a-uuid"},
        {"page_id": 12},
        {"page_ids": "0193a1b2-0000-7000-8000-000000000ca1"},
    ],
)
def test_a_malformed_payload_is_refused(change):
    payload = _event().payload() | change
    with pytest.raises(InvalidEventError, match="invalid payload"):
        SampleArchived.from_payload(payload)


def test_a_payload_with_other_fields_is_refused():
    payload = _event().payload()
    with pytest.raises(InvalidEventError, match="payload fields"):
        SampleArchived.from_payload(payload | {"extra": 1})
    del payload["number"]
    with pytest.raises(InvalidEventError, match="payload fields"):
        SampleArchived.from_payload(payload)


def test_a_float_field_is_refused():
    with pytest.raises(InvalidEventError, match="identifiers"):
        _event(number=1.5).payload()


def test_the_aggregate_field_must_hold_a_uuid():
    with pytest.raises(InvalidEventError, match="is a UUID"):
        _ = _event(page_id="not-a-uuid").aggregate_id


def test_a_type_declared_twice_is_refused():
    with pytest.raises(InvalidEventError, match="declared twice"):

        @dataclass(frozen=True, kw_only=True, slots=True)
        class OtherSample(DomainEvent):
            event_type: ClassVar[str] = "SampleArchived"
            aggregate_type: ClassVar[str] = "page"
            aggregate_field: ClassVar[str] = "page_id"

            page_id: UUID


@pytest.mark.parametrize(
    ("event_type", "aggregate_type", "version", "message"),
    [
        ("sample_archived", "page", 1, "PascalCase"),
        ("SampleBadAggregate", "Page", 1, "aggregate_type"),
        ("SampleBadVersion", "page", 0, "version"),
    ],
)
def test_malformed_declarations_are_refused(event_type, aggregate_type, version, message):
    namespace = {
        "event_type": event_type,
        "aggregate_type": aggregate_type,
        "aggregate_field": "page_id",
        "version": version,
        "__annotations__": {"page_id": "UUID"},
    }
    with pytest.raises(InvalidEventError, match=message):
        type("Malformed", (DomainEvent,), namespace)


# --- subscriptions (E2.3b) -----------------------------------------------------------------


@pytest.fixture
def no_subscriptions():
    unsubscribe_all(SampleArchived)
    yield
    unsubscribe_all(SampleArchived)


def test_subscriptions_are_kept_in_declaration_order(no_subscriptions):
    first = subscribe(SampleArchived, handler="ingestion.recognize_page", queue="ingest")
    second = subscribe(SampleArchived, handler="publication.on_page_archived", queue="publication")
    assert subscriptions_for("SampleArchived") == (first, second)
    assert first == Subscription("SampleArchived", "ingestion.recognize_page", "ingest")
    assert subscriptions_for("NobodyListens") == ()


def test_subscribing_twice_is_harmless_but_not_on_another_queue(no_subscriptions):
    subscribe(SampleArchived, handler="search.index_page", queue="default")
    subscribe(SampleArchived, handler="search.index_page", queue="default")
    assert len(subscriptions_for("SampleArchived")) == 1
    with pytest.raises(InvalidEventError, match="already subscribed on default"):
        subscribe(SampleArchived, handler="search.index_page", queue="fixity")


@pytest.mark.parametrize(
    ("handler", "queue", "message"),
    [
        ("index_page", "default", "<module>.<name>"),
        ("Search.index_page", "default", "<module>.<name>"),
        ("search.index_page", "elsewhere", "unknown queue"),
    ],
)
def test_bad_subscriptions_are_refused(no_subscriptions, handler, queue, message):
    with pytest.raises(InvalidEventError, match=message):
        subscribe(SampleArchived, handler=handler, queue=queue)


def test_only_declared_events_can_be_subscribed():
    with pytest.raises(InvalidEventError, match="undeclared event"):
        subscribe(DomainEvent, handler="search.index_page", queue="default")
