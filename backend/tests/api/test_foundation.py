import json
import logging
from io import StringIO
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from cmam_dhrs.core.logging import request_id_context


@pytest.mark.parametrize("path", ["/health", "/api/v1/health"])
async def test_health(client, path):
    response = await client.get(path)
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "cmam-dhrs-api",
        "version": "0.1.0",
        "environment": "test",
    }
    assert UUID(response.headers["X-Request-ID"]).version == 4


@pytest.mark.parametrize("incoming", [str(uuid4()), "invalid", "x" * 1000])
async def test_request_id(client, incoming):
    response = await client.get("/health", headers={"X-Request-ID": incoming})
    received = response.headers["X-Request-ID"]
    assert UUID(received).version == 4
    if len(incoming) == 36:
        assert received == incoming
    else:
        assert received != incoming
    assert request_id_context.get() is None


@pytest.mark.parametrize(
    ("postgres_ok", "redis_ok", "required", "status", "state"),
    [
        (True, True, True, 200, "ok"),
        (False, True, True, 503, "unavailable"),
        (True, False, True, 503, "unavailable"),
        (False, False, False, 503, "unavailable"),
        (True, False, False, 200, "degraded"),
    ],
)
async def test_readiness(client, app, monkeypatch, postgres_ok, redis_ok, required, status, state):
    monkeypatch.setattr(
        "cmam_dhrs.api.health.database_available", AsyncMock(return_value=postgres_ok)
    )
    monkeypatch.setattr("cmam_dhrs.api.health.redis_available", AsyncMock(return_value=redis_ok))
    app.state.settings.redis_required = required
    response = await client.get("/health/ready")
    assert response.status_code == status
    assert response.json() == {
        "status": state,
        "checks": {
            "postgres": "ok" if postgres_ok else "unavailable",
            "redis": "ok" if redis_ok else "unavailable",
        },
    }
    assert response.headers["Cache-Control"] == "no-store"


async def test_validation_redacts_input(client):
    secret = "private-health-data"
    response = await client.post("/_test/validation", json={"count": secret})
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "VALIDATION_ERROR"
    assert body["request_id"] == response.headers["X-Request-ID"]
    assert body["details"]["issues"][0]["location"] == ["body", "count"]
    assert secret not in response.text


async def test_malformed_json(client):
    response = await client.post("/_test/validation", content="{invalid-secret-json")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "invalid-secret-json" not in response.text


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/missing", 404, "NOT_FOUND"),
        ("/_test/domain", 409, "CONFLICT"),
        ("/_test/unexpected", 500, "INTERNAL_SERVER_ERROR"),
    ],
)
async def test_errors(client, path, status, code):
    request_id = str(uuid4())
    response = await client.get(
        path, headers={"X-Request-ID": request_id, "Origin": "http://localhost:5173"}
    )
    assert response.status_code == status
    body = response.json()["error"]
    assert body["code"] == code
    assert body["request_id"] == response.headers["X-Request-ID"] == request_id
    assert "sensitive" not in response.text
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"


async def test_method_not_allowed(client):
    response = await client.post("/health")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert "GET" in response.headers["Allow"]


async def test_docs_and_openapi(client):
    assert (await client.get("/docs")).status_code == 200
    schema = (await client.get("/openapi.json")).json()
    assert "/api/v1/health" in schema["paths"]
    assert schema["paths"]["/health"]["get"]["responses"]["422"]["content"]["application/json"][
        "schema"
    ]["$ref"].endswith("ErrorResponse")


async def test_cors_preflight(client):
    response = await client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Request-ID",
        },
    )
    assert response.status_code == 200
    assert UUID(response.headers["X-Request-ID"]).version == 4
    rejected = await client.get("/health", headers={"Origin": "https://untrusted.example"})
    assert "Access-Control-Allow-Origin" not in rejected.headers


async def test_structured_logs_redact_request(client, monkeypatch):
    stream = StringIO()
    for handler in logging.getLogger().handlers:
        if handler.formatter.__class__.__name__ == "JsonFormatter":
            monkeypatch.setattr(handler, "stream", stream)
    request_id = str(uuid4())
    await client.get(
        "/health?token=private-query-token",
        headers={
            "Authorization": "Bearer private-auth-token",
            "X-Request-ID": request_id,
        },
    )
    await client.get("/unknown-private-patient-id")
    await client.get("/_test/unexpected")
    output = stream.getvalue()
    records = [json.loads(line) for line in output.splitlines() if line.strip()]
    record = next(item for item in records if item.get("path") == "/health")
    assert record["request_id"] == request_id
    assert record["status_code"] == 200
    assert record["method"] == "GET"
    assert record["duration_ms"] >= 0
    assert record["timestamp"]
    assert "private-query-token" not in output
    assert "private-auth-token" not in output
    assert "unknown-private-patient-id" not in output
    assert "sensitive-database-password" not in output
