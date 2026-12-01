"""Technical log filter (SEC-06), correlation and access log (DEP-10)."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
import structlog
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from kimoko.core import clock
from kimoko.core.observability import (
    REDACTED_MARKER,
    CorrelationMiddleware,
    ForbiddenFieldFilter,
    ForbiddenLogField,
    configure_logging,
    configure_tracing,
    is_forbidden_key,
)

CANARY = "CANARY-91be-contenu-documentaire"
T0 = datetime(2026, 11, 23, 10, 14, 3, tzinfo=UTC)


@pytest.mark.parametrize(
    "key",
    [
        "text",
        "content",
        "title",
        "subject_label",
        "email",
        "Authorization",
        "token",
        "q",
        "archive_token",
        "contact_email",
        "page_title",
        "db_password",
        "request_body",
    ],
)
def test_forbidden_keys(key: str):
    assert is_forbidden_key(key)


@pytest.mark.parametrize(
    "key", ["organization_id", "user_id", "page_id", "status", "duration_ms", "operation"]
)
def test_allowed_keys(key: str):
    assert not is_forbidden_key(key)


def test_filter_removes_nested_forbidden_fields():
    event = ForbiddenFieldFilter(strict=False)(
        None,
        "info",
        {
            "event": "page_archived",
            "page_id": "p1",
            "title": CANARY,
            "details": {"number": 12, "content": CANARY, "blocks": [{"text": CANARY, "n": 1}]},
        },
    )
    assert CANARY not in json.dumps(event)
    assert event["page_id"] == "p1"
    assert event["details"] == {"number": 12, "blocks": [{"n": 1}]}
    assert event[REDACTED_MARKER] == ["details.blocks.text", "details.content", "title"]


def test_strict_filter_refuses_the_event():
    with pytest.raises(ForbiddenLogField, match="email"):
        ForbiddenFieldFilter(strict=True)(None, "info", {"event": "x", "email": CANARY})


@pytest.fixture
def json_logs() -> Iterator[io.StringIO]:
    stream = io.StringIO()
    configure_logging("api-test", level="INFO", strict=False, stream=stream)
    yield stream
    structlog.reset_defaults()
    logging.getLogger().handlers.clear()


def _lines(stream: io.StringIO) -> list[dict[str, object]]:
    return [json.loads(line) for line in stream.getvalue().splitlines() if line]


def test_structlog_and_stdlib_records_are_json_and_filtered(
    json_logs: io.StringIO,
):
    with clock.use_clock(clock.FrozenClock(T0)):
        structlog.get_logger("kimoko.test").info("document_created", content=CANARY, n=1)
        logging.getLogger("sqlalchemy.engine").warning("raw %s", "x", extra={"text": CANARY})
    lines = _lines(json_logs)
    assert CANARY not in json.dumps(lines)
    assert lines[0]["event"] == "document_created"
    assert lines[0]["service"] == "api-test"
    assert lines[0]["timestamp"] == "2026-11-23T10:14:03Z"
    assert lines[0][REDACTED_MARKER] == ["content"]
    assert lines[1]["level"] == "warning"


def test_exceptions_are_logged_by_type_only(json_logs: io.StringIO):
    try:
        raise RuntimeError(CANARY)
    except RuntimeError:
        structlog.get_logger("kimoko.test").exception("failed")
    (line,) = _lines(json_logs)
    assert line["exception_type"] == "RuntimeError"
    assert CANARY not in json.dumps(line)


def test_request_id_and_access_log_without_query(json_logs: io.StringIO):
    app = FastAPI()

    @app.get("/api/v1/pages/{page_id}")
    async def page(page_id: str) -> dict[str, str]:
        structlog.get_logger("kimoko.test").info("inside")
        return {"id": page_id}

    client = TestClient(CorrelationMiddleware(app))
    response = client.get(f"/api/v1/pages/p1?q={CANARY}", headers={"X-Request-Id": "abc-12345678"})
    generated = client.get("/api/v1/pages/p2", headers={"X-Request-Id": "bad\tid"})

    assert response.headers["x-request-id"] == "abc-12345678"
    assert generated.headers["x-request-id"].startswith("req_")
    lines = _lines(json_logs)
    assert CANARY not in json.dumps(lines)
    inside = next(line for line in lines if line["event"] == "inside")
    assert inside["request_id"] == "abc-12345678"
    access = next(line for line in lines if line["event"] == "http_request")
    assert access["path"] == "/api/v1/pages/{page_id}"
    assert access["status"] == 200


def test_access_log_restores_the_prefix_of_included_routers(json_logs: io.StringIO):
    router = APIRouter()

    @router.get("/pages/{page_id}")
    async def page(page_id: str) -> dict[str, str]:
        return {"id": page_id}

    @router.get("/health")
    async def health() -> dict[str, str]:
        return {}

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    client = TestClient(CorrelationMiddleware(app))
    client.get(f"/api/v1/pages/{CANARY}")
    client.get("/api/v1/health")
    client.get(f"/api/v1/unknown?q={CANARY}")

    paths = [line["path"] for line in _lines(json_logs) if line["event"] == "http_request"]
    assert paths == ["/api/v1/pages/{page_id}", "/api/v1/health", "/api/v1/unknown"]


def test_uvicorn_access_log_is_disabled(json_logs: io.StringIO):
    assert logging.getLogger("uvicorn.access").disabled


def test_tracing_without_endpoint_exports_nothing():
    provider = configure_tracing("api-test", None)
    assert provider.resource.attributes["service.name"] == "api-test"
    assert provider._active_span_processor._span_processors == ()
