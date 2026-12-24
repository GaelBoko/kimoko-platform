"""`PublicationReady` (E11.3b1, ADR 0072): identifiers only, rebuilt from its outbox payload."""

from __future__ import annotations

from uuid import UUID

import pytest

from kimoko.core.events import InvalidEventError, event_class
from kimoko.modules.publication.events import PublicationReady

REQUEST = UUID("01900000-0000-7000-8000-000000000001")
DOCUMENT = UUID("01900000-0000-7000-8000-000000000002")
RUN = UUID("01900000-0000-7000-8000-000000000003")


def _event() -> PublicationReady:
    return PublicationReady(request_id=REQUEST, document_id=DOCUMENT, run_id=RUN)


def test_the_payload_holds_the_three_identifiers_and_nothing_else():
    assert _event().payload() == {
        "request_id": str(REQUEST),
        "document_id": str(DOCUMENT),
        "run_id": str(RUN),
    }


def test_the_event_is_rebuilt_from_its_payload():
    assert PublicationReady.from_payload(_event().payload()) == _event()


def test_the_event_is_registered_on_the_request():
    assert event_class("PublicationReady") is PublicationReady
    assert PublicationReady.aggregate_type == "publication_request"
    assert PublicationReady.aggregate_field == "request_id"


def test_a_payload_without_the_run_is_refused():
    payload = _event().payload()
    del payload["run_id"]
    with pytest.raises(InvalidEventError):
        PublicationReady.from_payload(payload)
