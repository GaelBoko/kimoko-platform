"""`public_api.responses` (E11.4a): cache headers, surrogate keys and `ETag` / `304`."""

from __future__ import annotations

from uuid import UUID

from fastapi import Request
from pydantic import BaseModel

from kimoko.public_api.responses import CACHE_CONTROL, cached_json

P1 = UUID("01900000-0000-7000-8000-000000000001")
P2 = UUID("01900000-0000-7000-8000-000000000002")


class _Body(BaseModel):
    value: str


def _request(if_none_match: str | None = None) -> Request:
    headers = [] if if_none_match is None else [(b"if-none-match", if_none_match.encode())]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers})


def test_a_public_response_is_cacheable_and_keyed_by_publication():
    response = cached_json(_request(), _Body(value="x"), publication_ids=[P1, P2, P1])
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == CACHE_CONTROL
    assert response.headers["Surrogate-Key"] == f"pub-{P1} pub-{P2}"
    assert response.headers["ETag"].startswith('W/"')
    assert response.body == b'{"value":"x"}'


def test_a_response_without_publication_has_no_surrogate_key():
    assert "Surrogate-Key" not in cached_json(_request(), _Body(value="x")).headers


def test_a_matching_etag_answers_304_without_body():
    etag = cached_json(_request(), _Body(value="x")).headers["ETag"]
    again = cached_json(_request(f'"other", {etag}'), _Body(value="x"))
    assert again.status_code == 304
    assert again.body == b""
    changed = cached_json(_request(etag), _Body(value="y"))
    assert changed.status_code == 200
