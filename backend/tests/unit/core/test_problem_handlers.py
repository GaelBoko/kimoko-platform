from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from kimoko.core.errors import PROBLEM_CONTENT_TYPE, ErrorCode, KimokoError
from kimoko.core.problem_handlers import install_problem_handlers

CANARY = "CANARY-7f3c-contenu-prive"


class Body(BaseModel):
    title: str
    number: int


def _app() -> FastAPI:
    app = FastAPI()
    install_problem_handlers(app)

    @app.get("/sealed")
    async def sealed() -> None:
        raise KimokoError(ErrorCode.RATE_LIMITED, extensions={"retry_after": 30})

    @app.post("/items")
    async def create(body: Body) -> Body:
        return body

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError(f"SQL failed with parameter {CANARY}")

    return app


client = TestClient(_app(), raise_server_exceptions=False)


def test_business_error_is_problem_json():
    response = client.get("/sealed", headers={"Accept-Language": "en"})
    assert response.status_code == 429
    assert response.headers["content-type"] == PROBLEM_CONTENT_TYPE
    assert response.headers["retry-after"] == "30"
    assert response.json()["code"] == "RATE_LIMITED"
    assert response.json()["title"] == "Too many requests, try again later"


def test_validation_error_never_echoes_input():
    response = client.post("/items", json={"title": CANARY, "number": "not-a-number"})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["errors"] == [
        {"field": "number", "code": "INVALID", "message": "Cette valeur n'est pas valide"}
    ]
    assert CANARY not in response.text


def test_missing_field_is_required():
    response = client.post("/items", json={"number": 1})
    assert response.json()["errors"][0]["code"] == "REQUIRED"


def test_malformed_json_is_400():
    response = client.post(
        "/items", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400
    assert response.json()["code"] == "MALFORMED_REQUEST"


def test_unknown_route_is_not_found():
    response = client.get("/nothing")
    assert response.status_code == 404
    assert response.json()["code"] == "NOT_FOUND"


def test_unexpected_error_has_no_detail():
    response = client.get("/boom")
    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_ERROR"
    assert response.json()["detail"] is None
    assert CANARY not in response.text
