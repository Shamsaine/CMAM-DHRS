"""Opt-in, read-only probes and connection-local temp tables on a dedicated test DB."""

import os

import httpx
import pytest
from asgi_lifespan import LifespanManager
from sqlalchemy import text
from sqlalchemy.engine import make_url

from cmam_dhrs.api.dependencies import DatabaseSession
from cmam_dhrs.core.config import Settings
from cmam_dhrs.main import create_app

pytestmark = pytest.mark.integration


@pytest.fixture
def integration_settings():
    database_url = os.getenv("TEST_DATABASE_URL")
    redis_url = os.getenv("TEST_REDIS_URL")
    if not database_url or not redis_url:
        pytest.skip(
            "Set explicit TEST_DATABASE_URL and TEST_REDIS_URL for isolated integration tests"
        )
    url = make_url(database_url)
    if not url.database or not url.database.endswith("_test"):
        pytest.fail("Integration database name must end with _test; refusing a normal database")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=database_url,
        redis_url=redis_url,
        secret_key="integration-test-key",
        cors_origins=[],
    )


async def test_infrastructure_and_real_session_dependency(integration_settings):
    app = create_app(integration_settings)

    @app.get("/_test/database")
    async def database_probe(session: DatabaseSession, same: DatabaseSession):
        result = await session.scalar(text("SELECT 1"))
        return {"result": result, "same_session": session is same}

    async with LifespanManager(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/health/ready")
            assert response.status_code == 200
            assert response.json()["checks"] == {"postgres": "ok", "redis": "ok"}
            assert (await client.get("/_test/database")).json() == {
                "result": 1,
                "same_session": True,
            }
        async with app.state.database.session_factory() as session:
            assert await session.scalar(text("SHOW timezone")) == "UTC"
            await session.execute(
                text("CREATE TEMP TABLE foundation_probe (id integer) ON COMMIT DROP")
            )
            await session.execute(text("INSERT INTO foundation_probe VALUES (1)"))
            await session.rollback()
            assert (
                await session.scalar(text("SELECT to_regclass('pg_temp.foundation_probe')")) is None
            )
