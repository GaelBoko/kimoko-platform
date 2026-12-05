"""`core.idempotency` without database (API_SPECIFICATION.md §5.1, E2.5)."""

from __future__ import annotations

from uuid import UUID

import pytest
from starlette.requests import Request

from kimoko.core import idempotency
from kimoko.core.errors import ErrorCode, KimokoError
from kimoko.core.idempotency import (
    IdempotencyStore,
    IdempotentRequest,
    ReplayedResponse,
    StoredResponse,
    request_hash,
)

ORG = UUID("0193a1b2-0000-7000-8000-0000000000b1")
USER = UUID("0193a1b2-0000-7000-8000-0000000000c1")


def _request(headers: dict[str, str]) -> Request:
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/audit:verify",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
    }
    return Request(scope)


def _pending(**changes: object) -> IdempotentRequest:
    values: dict[str, object] = {
        "user_id": USER,
        "key": "0193a1b2-key",
        "organization_id": ORG,
        "method_path": "POST /audit:verify",
        "request_hash": request_hash("POST", "/api/v1/audit:verify", ORG, b""),
    }
    values.update(changes)
    return IdempotentRequest(**values)  # type: ignore[arg-type]


def test_the_hash_covers_method_path_organisation_and_body():
    base = request_hash("POST", "/a", ORG, b"{}")
    assert base == request_hash("post", "/a", ORG, b"{}")
    assert (
        len(
            {
                base,
                request_hash("PUT", "/a", ORG, b"{}"),
                request_hash("POST", "/b", ORG, b"{}"),
                request_hash("POST", "/a", None, b"{}"),
                request_hash("POST", "/a", ORG, b"{ }"),
            }
        )
        == 5
    )


def test_a_stored_row_of_the_same_request_is_replayed_any_other_is_a_reuse():
    pending = _pending()
    row = {
        "method_path": pending.method_path,
        "request_hash": pending.request_hash,
        "response_status": 202,
        "response_body": {"id": "x"},
        "response_headers": {"Location": "/api/v1/audit/verifications/x"},
    }
    replay = pending.outcome(row)  # type: ignore[arg-type]
    assert isinstance(replay, ReplayedResponse)
    response = replay.stored.response()
    assert response.status_code == 202
    assert response.headers["location"] == "/api/v1/audit/verifications/x"
    for change in ({"request_hash": "0" * 64}, {"method_path": "POST /other"}):
        reused = pending.outcome({**row, **change})  # type: ignore[arg-type]
        assert isinstance(reused, KimokoError)
        assert reused.code is ErrorCode.IDEMPOTENCY_KEY_REUSED
        assert reused.status == 409


def test_only_success_responses_and_location_are_stored():
    with pytest.raises(ValueError, match="success"):
        StoredResponse(409, {})
    with pytest.raises(ValueError, match="not replayable"):
        StoredResponse(200, {}, {"Set-Cookie": "x"})
    rendered = idempotency.render(201, {"when": UUID(int=1)}, {"Location": "/x"})
    assert rendered.body == {"when": str(UUID(int=1))}


class _NoDatabase:
    def __call__(self) -> object:
        raise AssertionError("no database access expected")


async def test_a_missing_key_is_428_where_mandatory_and_none_elsewhere():
    store = IdempotencyStore(_NoDatabase())  # type: ignore[arg-type]
    assert await store.begin(_request({}), USER, ORG, required=False) is None
    with pytest.raises(KimokoError) as required:
        await store.begin(_request({}), USER, ORG, required=True)
    assert (required.value.code, required.value.status) == (
        ErrorCode.IDEMPOTENCY_KEY_REQUIRED,
        428,
    )


@pytest.mark.parametrize("key", ["short", "x" * 129, "with space1", "accentué-key"])
async def test_a_malformed_key_is_a_validation_error(key: str):
    store = IdempotencyStore(_NoDatabase())  # type: ignore[arg-type]
    with pytest.raises(KimokoError) as error:
        await store.begin(_request({"Idempotency-Key": key}), USER, ORG, required=False)
    assert error.value.code is ErrorCode.VALIDATION_ERROR
    assert [f.field for f in error.value.field_errors] == ["Idempotency-Key"]
