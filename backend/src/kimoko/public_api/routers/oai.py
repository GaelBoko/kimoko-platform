"""OAI-PMH 2.0 at `/oai` (API_SPECIFICATION.md §11; E11.5, ADR 0077).

`GET` and `POST` (form) as the protocol requires; `oai_dc` only; one set per organisation; one
record per publication, deleted records kept (`deletedRecord=persistent`, DB-26). Lists come
100 records at a time behind a signed `resumptionToken` that carries the original arguments.
Protocol errors answer 200 with `<error>`. Not in the OpenAPI contract: the protocol defines it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Final
from urllib.parse import parse_qsl
from xml.etree import ElementTree as ET

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from kimoko.core import clock
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.public_api.dependencies import CursorSigner, cursor_signer, public_session
from kimoko.public_api.oai_protocol import (
    METADATA_PREFIX,
    OaiError,
    OaiRecord,
    OaiRequest,
    Repository,
    envelope,
    get_record,
    identify,
    list_metadata_formats,
    list_records,
    list_sets,
    parse_request,
)
from kimoko.public_api.repositories import oai as repository
from kimoko.public_api.repositories.oai import ListFilters
from kimoko.public_api.responses import cached_bytes

__all__ = ["OAI_PATH", "oai_repository", "router"]

router = APIRouter(include_in_schema=False)

OAI_PATH: Final = "/oai"
PAGE_SIZE: Final = 100
MAX_FORM_BYTES: Final = 8192
_XML: Final = "text/xml; charset=utf-8"
_TOKEN_SCOPE: Final = "oai"  # noqa: S105  # a cursor scope, not a secret


def oai_repository(request: Request) -> Repository:
    value = getattr(request.app.state, "oai_repository", None)
    if not isinstance(value, Repository):
        raise KimokoError(ErrorCode.SERVICE_UNAVAILABLE)
    return value


Session = Annotated[AsyncSession, Depends(public_session)]
Signer = Annotated[CursorSigner, Depends(cursor_signer)]
Identity = Annotated[Repository, Depends(oai_repository)]


@router.get(OAI_PATH)
async def oai_get(
    request: Request, session: Session, signer: Signer, identity: Identity
) -> Response:
    return await _answer(
        request, list(request.query_params.multi_items()), session, signer, identity
    )


@router.post(OAI_PATH)
async def oai_post(
    request: Request, session: Session, signer: Signer, identity: Identity
) -> Response:
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    body = await request.body()
    if content_type != "application/x-www-form-urlencoded" or len(body) > MAX_FORM_BYTES:
        pairs: list[tuple[str, str]] = [("verb", "")]  # answered as badVerb
    else:
        try:
            pairs = parse_qsl(body.decode("utf-8"), keep_blank_values=True, strict_parsing=False)
        except UnicodeDecodeError:
            pairs = [("verb", "")]
    return await _answer(request, pairs, session, signer, identity)


async def _answer(
    request: Request,
    pairs: list[tuple[str, str]],
    session: AsyncSession,
    signer: CursorSigner,
    identity: Repository,
) -> Response:
    now = clock.now()
    parsed: OaiRequest | None = None
    try:
        parsed = parse_request(pairs)
        body = await _body(parsed, session, signer, identity, now)
        payload = envelope(response_date=now, base_url=identity.base_url, request=parsed, body=body)
    except OaiError as error:
        # §3.2: on badVerb and badArgument the request is echoed without its arguments.
        echoed = None if error.code in {"badVerb", "badArgument"} else parsed
        payload = envelope(
            response_date=now, base_url=identity.base_url, request=echoed, error=error
        )
    return cached_bytes(request, payload, _XML)


async def _body(
    request: OaiRequest,
    session: AsyncSession,
    signer: CursorSigner,
    identity: Repository,
    now: datetime,
) -> ET.Element:
    if request.verb == "Identify":
        earliest = await repository.earliest_datestamp(session) or now
        return identify(identity, earliest)
    if request.verb == "ListMetadataFormats":
        if request.identifier is not None:
            await _existing(session, now, request.identifier)
        return list_metadata_formats()
    if request.verb == "ListSets":
        if request.resumption_token is not None:
            raise OaiError("badResumptionToken", "The token is invalid or has expired")
        return list_sets(await repository.list_sets(session))
    if request.verb == "GetRecord":
        assert request.identifier is not None
        return get_record(await _existing(session, now, request.identifier))
    return await _list(request, session, signer, now)


async def _existing(session: AsyncSession, now: datetime, identifier: str) -> OaiRecord:
    record = await repository.read_record(session, now=now, identifier=identifier)
    if record is None:
        raise OaiError("idDoesNotExist", "No such identifier")
    return record


async def _list(
    request: OaiRequest, session: AsyncSession, signer: CursorSigner, now: datetime
) -> ET.Element:
    resumed = request.resumption_token is not None
    after: str | None = None
    if request.resumption_token is not None:
        request, after = _resume(request, signer)
    filters = ListFilters(
        set_spec=request.set_spec, date_from=request.date_from, date_until=request.date_until
    )
    records = await repository.list_records(
        session, now=now, filters=filters, after=after, limit=PAGE_SIZE + 1
    )
    if not records:
        raise OaiError("noRecordsMatch", "No record matches the request")
    more = len(records) > PAGE_SIZE
    records = records[:PAGE_SIZE]
    token = None
    if more:
        token = signer.encode(
            _TOKEN_SCOPE,
            [
                request.verb,
                request.set_spec,
                request.arguments.get("from"),
                request.arguments.get("until"),
                records[-1].identifier,
            ],
        )
    return list_records(request.verb, records, token, resumed=resumed)


def _resume(request: OaiRequest, signer: CursorSigner) -> tuple[OaiRequest, str]:
    """The original request a token stands for, and the identifier to continue after."""
    assert request.resumption_token is not None
    try:
        values = signer.decode(request.resumption_token, _TOKEN_SCOPE)
    except KimokoError as exc:
        raise OaiError("badResumptionToken", "The token is invalid or has expired") from exc
    if len(values) != 5 or values[0] != request.verb or not isinstance(values[4], str):
        raise OaiError("badResumptionToken", "The token is invalid or has expired")
    _, set_spec, raw_from, raw_until, after = values
    if not isinstance(after, str):
        raise OaiError("badResumptionToken", "The token is invalid or has expired")
    pairs = [("verb", request.verb), ("metadataPrefix", METADATA_PREFIX)]
    pairs += [
        (k, v)
        for k, v in (("set", set_spec), ("from", raw_from), ("until", raw_until))
        if isinstance(v, str)
    ]
    original = parse_request(pairs)
    # The token is echoed in `<request>`, as received.
    return (
        OaiRequest(
            verb=original.verb,
            arguments=request.arguments,
            metadata_prefix=original.metadata_prefix,
            set_spec=original.set_spec,
            date_from=original.date_from,
            date_until=original.date_until,
        ),
        after,
    )
