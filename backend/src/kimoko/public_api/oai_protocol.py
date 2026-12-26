"""OAI-PMH 2.0 for the public API (API_SPECIFICATION.md §11; E11.5, ADR 0077): pure parts.

Arguments are checked here (verb, allowed and required arguments, dates, one value each) and the
XML is built here with the standard library, values always escaped by it. No input/output: the
router reads `pub` and hands the rows to these functions. Only `oai_dc` is disseminated.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Final
from xml.etree import ElementTree as ET

__all__ = [
    "DC_ELEMENTS",
    "METADATA_PREFIX",
    "OaiError",
    "OaiRecord",
    "OaiRequest",
    "OaiSet",
    "Repository",
    "envelope",
    "format_datestamp",
    "get_record",
    "identify",
    "list_metadata_formats",
    "list_records",
    "list_sets",
    "parse_request",
]

OAI_NS: Final = "http://www.openarchives.org/OAI/2.0/"
OAI_DC_NS: Final = "http://www.openarchives.org/OAI/2.0/oai_dc/"
DC_NS: Final = "http://purl.org/dc/elements/1.1/"
XSI_NS: Final = "http://www.w3.org/2001/XMLSchema-instance"
OAI_SCHEMA: Final = "http://www.openarchives.org/OAI/2.0/OAI-PMH.xsd"
OAI_DC_SCHEMA: Final = "http://www.openarchives.org/OAI/2.0/oai_dc.xsd"
METADATA_PREFIX: Final = "oai_dc"
GRANULARITY: Final = "YYYY-MM-DDThh:mm:ssZ"
# The fifteen Dublin Core elements, in the order of the oai_dc schema.
DC_ELEMENTS: Final = (
    "title",
    "creator",
    "subject",
    "description",
    "publisher",
    "contributor",
    "date",
    "type",
    "format",
    "identifier",
    "source",
    "language",
    "relation",
    "coverage",
    "rights",
)

ET.register_namespace("", OAI_NS)
ET.register_namespace("oai_dc", OAI_DC_NS)
ET.register_namespace("dc", DC_NS)
ET.register_namespace("xsi", XSI_NS)

_LISTS: Final = frozenset({"ListIdentifiers", "ListRecords"})
_ALLOWED: Final[dict[str, frozenset[str]]] = {
    "Identify": frozenset(),
    "ListMetadataFormats": frozenset({"identifier"}),
    "ListSets": frozenset({"resumptionToken"}),
    "GetRecord": frozenset({"identifier", "metadataPrefix"}),
    "ListIdentifiers": frozenset({"metadataPrefix", "from", "until", "set", "resumptionToken"}),
    "ListRecords": frozenset({"metadataPrefix", "from", "until", "set", "resumptionToken"}),
}
_REQUIRED: Final[dict[str, frozenset[str]]] = {
    "GetRecord": frozenset({"identifier", "metadataPrefix"}),
    "ListIdentifiers": frozenset({"metadataPrefix"}),
    "ListRecords": frozenset({"metadataPrefix"}),
}
_DECLARATION: Final = b'<?xml version="1.0" encoding="UTF-8"?>\n'
# Characters XML 1.0 forbids: dropped from every text, so a response always parses.
_ILLEGAL: Final = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_DAY_LENGTH: Final = len("YYYY-MM-DD")
_SECOND_LENGTH: Final = len("YYYY-MM-DDThh:mm:ssZ")


class OaiError(Exception):
    """An OAI-PMH error (`<error code="...">`); the HTTP status stays 200 (protocol §3.6)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(code)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class OaiRequest:
    verb: str
    arguments: Mapping[str, str]  # the arguments as received, echoed in `<request>`
    identifier: str | None = None
    metadata_prefix: str | None = None
    set_spec: str | None = None
    date_from: datetime | None = None  # inclusive
    date_until: datetime | None = None  # exclusive: the end of the second or day given
    resumption_token: str | None = None


@dataclass(frozen=True, slots=True)
class Repository:
    name: str
    base_url: str
    admin_email: str


@dataclass(frozen=True, slots=True)
class OaiSet:
    spec: str
    name: str


@dataclass(frozen=True, slots=True)
class OaiRecord:
    identifier: str
    set_spec: str
    datestamp: datetime
    deleted: bool
    metadata: Mapping[str, object] | None  # Dublin Core: element -> list of strings


def parse_request(pairs: Sequence[tuple[str, str]]) -> OaiRequest:
    """The request from its arguments (GET query or POST form), or `OaiError`."""
    seen: dict[str, str] = {}
    for key, value in pairs:
        if key in seen:
            raise OaiError("badArgument", f"Repeated argument: {key}")
        seen[key] = value
    verb = seen.get("verb")
    if verb is None or verb not in _ALLOWED:
        raise OaiError("badVerb", "Illegal or missing verb")
    arguments = {k: v for k, v in seen.items() if k != "verb"}
    unknown = set(arguments) - _ALLOWED[verb]
    if unknown:
        raise OaiError("badArgument", "Illegal argument: " + ", ".join(sorted(unknown)))
    token = arguments.get("resumptionToken")
    if token is not None:
        if len(arguments) > 1:
            raise OaiError("badArgument", "resumptionToken is an exclusive argument")
        return OaiRequest(verb=verb, arguments=arguments, resumption_token=token)
    missing = _REQUIRED.get(verb, frozenset()) - set(arguments)
    if missing:
        raise OaiError("badArgument", "Missing argument: " + ", ".join(sorted(missing)))
    prefix = arguments.get("metadataPrefix")
    if prefix is not None and prefix != METADATA_PREFIX:
        raise OaiError("cannotDisseminateFormat", f"Only {METADATA_PREFIX} is disseminated")
    date_from, date_until = _range(arguments.get("from"), arguments.get("until"))
    return OaiRequest(
        verb=verb,
        arguments=arguments,
        identifier=arguments.get("identifier"),
        metadata_prefix=prefix,
        set_spec=arguments.get("set"),
        date_from=date_from,
        date_until=date_until,
    )


def _range(raw_from: str | None, raw_until: str | None) -> tuple[datetime | None, datetime | None]:
    parsed_from = _date(raw_from) if raw_from is not None else None
    parsed_until = _date(raw_until) if raw_until is not None else None
    if parsed_from and parsed_until and parsed_from[1] != parsed_until[1]:
        raise OaiError("badArgument", "from and until have different granularities")
    start = parsed_from[0] if parsed_from else None
    end = None
    if parsed_until:
        moment, length = parsed_until
        end = moment + (timedelta(days=1) if length == _DAY_LENGTH else timedelta(seconds=1))
    if start is not None and end is not None and start >= end:
        raise OaiError("badArgument", "from is later than until")
    return start, end


def _date(raw: str) -> tuple[datetime, int]:
    try:
        if len(raw) == _DAY_LENGTH:
            return datetime.combine(date.fromisoformat(raw), time(), UTC), _DAY_LENGTH
        if len(raw) == _SECOND_LENGTH and raw[10] == "T" and raw.endswith("Z"):
            moment = datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            return moment, _SECOND_LENGTH
    except ValueError:
        pass
    raise OaiError("badArgument", f"Illegal date: {raw}")


def format_datestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- XML ---------------------------------------------------------------------------------------


def _q(name: str) -> str:
    return f"{{{OAI_NS}}}{name}"


def _child(parent: ET.Element, name: str, text: str | None = None, **attributes: str) -> ET.Element:
    clean = {key: _clean(value) for key, value in attributes.items()}
    element = ET.SubElement(parent, _q(name), clean)
    if text is not None:
        element.text = _clean(text)
    return element


def _clean(text: str) -> str:
    return _ILLEGAL.sub("", text)


def envelope(
    *,
    response_date: datetime,
    base_url: str,
    request: OaiRequest | None,
    body: ET.Element | None = None,
    error: OaiError | None = None,
) -> bytes:
    """The whole response. `request` is None when the arguments were wrong: the `<request>`
    element then carries no attribute (protocol §3.2)."""
    root = ET.Element(_q("OAI-PMH"), {f"{{{XSI_NS}}}schemaLocation": f"{OAI_NS} {OAI_SCHEMA}"})
    _child(root, "responseDate", format_datestamp(response_date))
    attributes = {} if request is None else {"verb": request.verb, **request.arguments}
    _child(root, "request", base_url, **attributes)
    if error is not None:
        _child(root, "error", error.message, code=error.code)
    elif body is not None:
        root.append(body)
    return _DECLARATION + ET.tostring(root, encoding="unicode").encode("utf-8")


def identify(repository: Repository, earliest: datetime) -> ET.Element:
    element = ET.Element(_q("Identify"))
    _child(element, "repositoryName", repository.name)
    _child(element, "baseURL", repository.base_url)
    _child(element, "protocolVersion", "2.0")
    _child(element, "adminEmail", repository.admin_email)
    _child(element, "earliestDatestamp", format_datestamp(earliest))
    _child(element, "deletedRecord", "persistent")
    _child(element, "granularity", GRANULARITY)
    return element


def list_metadata_formats() -> ET.Element:
    element = ET.Element(_q("ListMetadataFormats"))
    fmt = _child(element, "metadataFormat")
    _child(fmt, "metadataPrefix", METADATA_PREFIX)
    _child(fmt, "schema", OAI_DC_SCHEMA)
    _child(fmt, "metadataNamespace", OAI_DC_NS)
    return element


def list_sets(sets: Iterable[OaiSet]) -> ET.Element:
    element = ET.Element(_q("ListSets"))
    for item in sets:
        node = _child(element, "set")
        _child(node, "setSpec", item.spec)
        _child(node, "setName", item.name)
    return element


def get_record(record: OaiRecord) -> ET.Element:
    element = ET.Element(_q("GetRecord"))
    element.append(_record(record))
    return element


def list_records(
    verb: str, records: Iterable[OaiRecord], resumption_token: str | None, *, resumed: bool
) -> ET.Element:
    """`ListRecords` or `ListIdentifiers`. The last page of a resumed list carries an empty
    `resumptionToken` (protocol §3.5)."""
    assert verb in _LISTS
    element = ET.Element(_q(verb))
    for record in records:
        element.append(_header(record) if verb == "ListIdentifiers" else _record(record))
    if resumption_token is not None:
        _child(element, "resumptionToken", resumption_token)
    elif resumed:
        _child(element, "resumptionToken")
    return element


def _header(record: OaiRecord) -> ET.Element:
    header = ET.Element(_q("header"), {"status": "deleted"} if record.deleted else {})
    _child(header, "identifier", record.identifier)
    _child(header, "datestamp", format_datestamp(record.datestamp))
    _child(header, "setSpec", record.set_spec)
    return header


def _record(record: OaiRecord) -> ET.Element:
    element = ET.Element(_q("record"))
    element.append(_header(record))
    if not record.deleted:
        metadata = _child(element, "metadata")
        metadata.append(_dublin_core(record.metadata or {}))
    return element


def _dublin_core(values: Mapping[str, object]) -> ET.Element:
    """Only the fifteen elements, only strings: anything else in `metadata_dc` is left out."""
    root = ET.Element(
        f"{{{OAI_DC_NS}}}dc", {f"{{{XSI_NS}}}schemaLocation": f"{OAI_DC_NS} {OAI_DC_SCHEMA}"}
    )
    for name in DC_ELEMENTS:
        raw = values.get(name)
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            if isinstance(item, str) and item:
                ET.SubElement(root, f"{{{DC_NS}}}{name}").text = _clean(item)
    return root
