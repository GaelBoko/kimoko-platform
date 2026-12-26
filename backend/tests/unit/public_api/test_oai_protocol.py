"""OAI-PMH arguments and XML (E11.5; API_SPECIFICATION.md §11; ADR 0077)."""

from __future__ import annotations

from datetime import UTC, datetime
from xml.etree import ElementTree as ET

import pytest

from kimoko.public_api.oai_protocol import (
    DC_ELEMENTS,
    OaiError,
    OaiRecord,
    OaiSet,
    Repository,
    envelope,
    get_record,
    identify,
    list_records,
    list_sets,
    parse_request,
)

NS = {
    "o": "http://www.openarchives.org/OAI/2.0/",
    "oai_dc": "http://www.openarchives.org/OAI/2.0/oai_dc/",
    "dc": "http://purl.org/dc/elements/1.1/",
}
AT = datetime(2026, 12, 26, 9, 30, 15, 123456, tzinfo=UTC)
BASE = "https://portail.example/oai"
LIVE = OaiRecord(
    identifier="oai:portail.example:fonds-a/journal",
    set_spec="fonds-a",
    datestamp=AT,
    deleted=False,
    metadata={
        "rights": ["CC-BY-4.0"],
        "title": ["Journal <de> terrain & co"],
        "identifier": ["fonds-a/journal", "https://portail.example/p/fonds-a/journal"],
        "creator": "not a list but kept",
        "unknown": ["left out"],
        "subject": [1, "", "histoire"],
        "description": ["bad\x00char\x0bs"],
    },
)
GONE = OaiRecord(
    identifier="oai:portail.example:fonds-a/retire",
    set_spec="fonds-a",
    datestamp=AT,
    deleted=True,
    metadata=None,
)


def _parse(payload: bytes) -> ET.Element:
    assert payload.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n')
    return ET.fromstring(payload)  # noqa: S314  # our own output, never a received document


def _envelope(body: ET.Element, **arguments: str) -> ET.Element:
    request = parse_request([("verb", body.tag.split("}")[1]), *arguments.items()])
    return _parse(envelope(response_date=AT, base_url=BASE, request=request, body=body))


# --- arguments ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("pairs", "code"),
    [
        ([], "badVerb"),
        ([("verb", "Nothing")], "badVerb"),
        ([("verb", "Identify"), ("verb", "Identify")], "badArgument"),
        ([("verb", "Identify"), ("set", "a")], "badArgument"),
        ([("verb", "GetRecord"), ("identifier", "x")], "badArgument"),
        ([("verb", "ListRecords")], "badArgument"),
        ([("verb", "ListRecords"), ("metadataPrefix", "marc21")], "cannotDisseminateFormat"),
        ([("verb", "ListRecords"), ("resumptionToken", "t"), ("set", "a")], "badArgument"),
        (
            [("verb", "ListRecords"), ("metadataPrefix", "oai_dc"), ("from", "2026-13-01")],
            "badArgument",
        ),
        (
            [("verb", "ListRecords"), ("metadataPrefix", "oai_dc"), ("from", "2026-12-01T10:00")],
            "badArgument",
        ),
        (
            [
                ("verb", "ListRecords"),
                ("metadataPrefix", "oai_dc"),
                ("from", "2026-12-01"),
                ("until", "2026-12-02T00:00:00Z"),
            ],
            "badArgument",
        ),
        (
            [
                ("verb", "ListRecords"),
                ("metadataPrefix", "oai_dc"),
                ("from", "2026-12-02"),
                ("until", "2026-12-01"),
            ],
            "badArgument",
        ),
    ],
)
def test_wrong_requests_are_protocol_errors(pairs, code):
    with pytest.raises(OaiError) as caught:
        parse_request(pairs)
    assert caught.value.code == code


def test_dates_are_inclusive_at_their_granularity():
    days = parse_request(
        [
            ("verb", "ListIdentifiers"),
            ("metadataPrefix", "oai_dc"),
            ("from", "2026-12-01"),
            ("until", "2026-12-01"),
        ]
    )
    assert days.date_from == datetime(2026, 12, 1, tzinfo=UTC)
    assert days.date_until == datetime(2026, 12, 2, tzinfo=UTC)
    seconds = parse_request(
        [
            ("verb", "ListRecords"),
            ("metadataPrefix", "oai_dc"),
            ("until", "2026-12-01T10:00:00Z"),
            ("set", "fonds-a"),
        ]
    )
    assert seconds.date_until == datetime(2026, 12, 1, 10, 0, 1, tzinfo=UTC)
    assert seconds.set_spec == "fonds-a"


def test_a_resumption_token_stands_alone():
    request = parse_request([("verb", "ListRecords"), ("resumptionToken", "abc")])
    assert request.resumption_token == "abc"
    assert request.arguments == {"resumptionToken": "abc"}


# --- XML ---------------------------------------------------------------------------------------


def test_identify_declares_persistent_deletions_and_second_granularity():
    root = _envelope(identify(Repository("Kimoko", BASE, "oai@example.org"), AT))
    assert root.findtext("o:responseDate", namespaces=NS) == "2026-12-26T09:30:15Z"
    assert root.find("o:request", NS).attrib == {"verb": "Identify"}
    assert root.findtext("o:request", namespaces=NS) == BASE
    node = root.find("o:Identify", NS)
    assert node.findtext("o:baseURL", namespaces=NS) == BASE
    assert node.findtext("o:protocolVersion", namespaces=NS) == "2.0"
    assert node.findtext("o:adminEmail", namespaces=NS) == "oai@example.org"
    assert node.findtext("o:deletedRecord", namespaces=NS) == "persistent"
    assert node.findtext("o:granularity", namespaces=NS) == "YYYY-MM-DDThh:mm:ssZ"


def test_an_error_echoes_no_argument_when_asked():
    payload = envelope(
        response_date=AT, base_url=BASE, request=None, error=OaiError("badVerb", "Illegal")
    )
    root = _parse(payload)
    assert root.find("o:request", NS).attrib == {}
    assert root.find("o:error", NS).attrib == {"code": "badVerb"}


def test_a_record_carries_only_the_fifteen_elements_in_order_and_escaped():
    root = _envelope(get_record(LIVE), identifier=LIVE.identifier, metadataPrefix="oai_dc")
    record = root.find("o:GetRecord/o:record", NS)
    header = record.find("o:header", NS)
    assert "status" not in header.attrib
    assert header.findtext("o:datestamp", namespaces=NS) == "2026-12-26T09:30:15Z"
    assert header.findtext("o:setSpec", namespaces=NS) == "fonds-a"
    dc = record.find("o:metadata/oai_dc:dc", NS)
    names = [child.tag.split("}")[1] for child in dc]
    assert names == sorted(names, key=DC_ELEMENTS.index)
    assert dc.findtext("dc:title", namespaces=NS) == "Journal <de> terrain & co"
    assert dc.findtext("dc:creator", namespaces=NS) == "not a list but kept"
    assert [e.text for e in dc.findall("dc:subject", NS)] == ["histoire"]
    assert dc.findtext("dc:description", namespaces=NS) == "badchars"
    assert len(dc.findall("dc:identifier", NS)) == 2
    assert dc.find("dc:unknown", NS) is None


def test_a_deleted_record_has_a_header_and_no_metadata():
    root = _envelope(get_record(GONE), identifier=GONE.identifier, metadataPrefix="oai_dc")
    record = root.find("o:GetRecord/o:record", NS)
    assert record.find("o:header", NS).attrib == {"status": "deleted"}
    assert record.find("o:metadata", NS) is None


def test_lists_and_their_resumption_token():
    first = list_records("ListIdentifiers", [LIVE, GONE], "next", resumed=False)
    assert [e.tag.split("}")[1] for e in first] == ["header", "header", "resumptionToken"]
    assert first.findtext("o:resumptionToken", namespaces=NS) == "next"
    last = list_records("ListRecords", [LIVE], None, resumed=True)
    token = last.find("o:resumptionToken", NS)
    assert token is not None
    assert not token.text  # the last page of a resumed list: an empty token
    alone = list_records("ListRecords", [LIVE], None, resumed=False)
    assert alone.find("o:resumptionToken", NS) is None


def test_sets_are_listed_with_their_name():
    node = list_sets([OaiSet("fonds-a", "Fonds A & B")])
    assert node.findtext("o:set/o:setSpec", namespaces=NS) == "fonds-a"
    assert node.findtext("o:set/o:setName", namespaces=NS) == "Fonds A & B"
