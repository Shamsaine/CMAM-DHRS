import os
from importlib import import_module
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from asgi_lifespan import LifespanManager
from pydantic import BaseModel, Field

from cmam_dhrs.api.dependencies import DatabaseSession
from cmam_dhrs.core.config import Settings
from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.main import create_app


@pytest.fixture(autouse=True)
def isolated_settings_environment(monkeypatch):
    """Host/developer application settings must not influence any test."""
    names = {name.upper() for name in Settings.model_fields}
    for name in list(os.environ):
        if name.upper() in names:
            monkeypatch.delenv(name)


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+asyncpg://test:test@localhost:55433/cmam_dhrs_test",
        redis_url="redis://localhost:6380/0",
        secret_key="test-only-key",
        cors_origins=["http://localhost:5173"],
    )


@pytest.fixture
def infrastructure(monkeypatch):
    module = import_module("cmam_dhrs.core.lifespan")
    database = MagicMock()
    database.close = AsyncMock()
    redis = MagicMock()
    redis.aclose = AsyncMock()
    monkeypatch.setattr(module, "Database", lambda settings: database)
    monkeypatch.setattr(module, "create_redis", lambda settings: redis)
    monkeypatch.setattr(module, "database_available", AsyncMock(return_value=True))
    monkeypatch.setattr(module, "redis_available", AsyncMock(return_value=True))
    return database, redis


class ProbeInput(BaseModel):
    count: int = Field(ge=1)


@pytest.fixture
def app(settings, infrastructure):
    app = create_app(settings)

    @app.post("/_test/validation")
    async def validation_probe(body: ProbeInput):
        return body

    @app.get("/_test/domain")
    async def domain_probe():
        raise ApplicationError("CONFLICT", "A safe conflict message", status_code=409)

    @app.get("/_test/unexpected")
    async def unexpected_probe():
        raise RuntimeError("sensitive-database-password-and-health-payload")

    @app.get("/_test/session")
    async def session_probe(first: DatabaseSession, second: DatabaseSession):
        return {"same_session": first is second}

    return app


@pytest.fixture
async def client(app):
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client
