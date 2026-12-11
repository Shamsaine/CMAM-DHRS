from unittest.mock import AsyncMock

import pytest
from asgi_lifespan import LifespanManager


async def test_resources_closed_after_success(app, infrastructure):
    database, redis = infrastructure
    async with LifespanManager(app):
        assert app.state.database is database
        assert app.state.redis is redis
    database.close.assert_awaited_once()
    redis.aclose.assert_awaited_once()


@pytest.mark.parametrize("failure", ["database_available", "redis_available"])
async def test_required_startup_failure_cleans_up(app, infrastructure, monkeypatch, failure):
    monkeypatch.setattr(f"cmam_dhrs.core.lifespan.{failure}", AsyncMock(return_value=False))
    with pytest.raises(RuntimeError, match="Required infrastructure is unavailable"):
        async with LifespanManager(app):
            pass
    database, redis = infrastructure
    database.close.assert_awaited_once()
    redis.aclose.assert_awaited_once()


async def test_explicit_optional_redis_policy(app, monkeypatch):
    app.state.settings.redis_required = False
    monkeypatch.setattr("cmam_dhrs.core.lifespan.redis_available", AsyncMock(return_value=False))
    async with LifespanManager(app):
        assert app.state.redis is not None
