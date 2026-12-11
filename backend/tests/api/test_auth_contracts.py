from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import Response
from redis.exceptions import ConnectionError as RedisConnectionError

from cmam_dhrs.core.config import Settings
from cmam_dhrs.modules.auth.cookies import clear_refresh_cookie, set_refresh_cookie
from cmam_dhrs.modules.auth.exceptions import AuthError
from cmam_dhrs.modules.auth.rate_limit import LoginThrottle
from cmam_dhrs.shared.datetime import utc_now


async def test_auth_openapi(client):
    schema = (await client.get("/openapi.json")).json()
    assert schema["components"]["securitySchemes"]["BearerAccessToken"] == {
        "type": "http",
        "scheme": "bearer",
        "description": "Short-lived access JWT from the JSON login endpoint.",
    }
    for path, method in [
        ("me", "get"),
        ("logout", "post"),
        ("logout-all", "post"),
        ("change-password", "post"),
    ]:
        assert schema["paths"][f"/api/v1/auth/{path}"][method]["security"] == [
            {"BearerAccessToken": []}
        ]
    for path in ("login", "activate", "refresh"):
        assert not schema["paths"][f"/api/v1/auth/{path}"]["post"].get("security")
    assert not any("register" in path or "signup" in path for path in schema["paths"])


@pytest.mark.parametrize(
    "authorization", [None, "Bearer malformed.jwt", "Basic abc", "Bearer " + "x" * 10000]
)
async def test_missing_or_invalid_bearer(client, authorization):
    response = await client.get(
        "/api/v1/auth/me", headers={"Authorization": authorization} if authorization else {}
    )
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-CSRF-Guard": "1", "Origin": "https://evil.example"},
        {"X-CSRF-Guard": "1", "Origin": "null"},
    ],
)
async def test_csrf_rejection(client, headers):
    response = await client.post("/api/v1/auth/refresh", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "AUTH_CSRF_REJECTED"


async def test_credentialed_cors(client):
    response = await client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-CSRF-Guard",
        },
    )
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert response.headers["Access-Control-Allow-Credentials"] == "true"


async def test_extremely_long_input_not_reflected(client):
    response = await client.post(
        "/api/v1/auth/login",
        headers={"X-CSRF-Guard": "1"},
        json={
            "email": "person@example.com",
            "password": "private-health-password-" * 1000,
        },
    )
    assert response.status_code == 422
    assert "private-health-password" not in response.text


def test_production_cookie_attributes(settings):
    config = settings.model_dump() | {
        "app_env": "production",
        "secret_key": "g9mRkL6xy8NaV4E2MqA7jb5XqU0HszZ3",
        "database_url": "postgresql+asyncpg://u:nondefault-db-password@localhost/db",
        "cors_origins": [],
        "auth_cookie_secure": True,
    }
    settings = Settings(_env_file=None, **config)
    response = Response()
    set_refresh_cookie(response, "synthetic-test-token", utc_now() + timedelta(days=14), settings)
    cookie = response.headers["set-cookie"]
    for expected in (
        "HttpOnly",
        "Secure",
        "SameSite=strict",
        "Path=/api/v1/auth",
        "expires=",
        "Max-Age=",
    ):
        assert expected in cookie
    assert "Domain=" not in cookie
    cleared = Response()
    clear_refresh_cookie(cleared, settings)
    assert "Max-Age=0" in cleared.headers["set-cookie"]
    assert "Path=/api/v1/auth" in cleared.headers["set-cookie"]


async def test_throttle_fails_closed_if_redis_unavailable(settings):
    settings.redis_required = False
    redis = AsyncMock()
    redis.eval.side_effect = RedisConnectionError("secret connection details")
    with pytest.raises(AuthError) as exc:
        await LoginThrottle(redis, settings).check("a@example.com", "127.0.0.1")
    assert exc.value.status_code == 503
    assert "secret" not in exc.value.message
