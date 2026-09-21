from unittest.mock import AsyncMock, MagicMock

import pytest
from starlette.requests import Request

from cmam_dhrs.core.health import database_available, redis_available
from cmam_dhrs.db.session import Database, get_db_session


async def test_engine_and_session_configuration(settings):
    database = Database(settings)
    try:
        assert database.engine.url.drivername == "postgresql+asyncpg"
        assert database.engine.pool._pre_ping is True
        assert database.session_factory.kw["expire_on_commit"] is False
    finally:
        await database.close()


async def test_dependency_reuses_session_and_closes(client, infrastructure):
    database, _ = infrastructure
    session = AsyncMock()
    context = database.session_factory.return_value
    context.__aenter__.return_value = session
    response = await client.get("/_test/session")
    assert response.json() == {"same_session": True}
    database.session_factory.assert_called_once()
    context.__aexit__.assert_awaited_once()
    session.commit.assert_not_awaited()


async def test_dependency_rolls_back_on_failure(app, infrastructure):
    database, _ = infrastructure
    app.state.database = database
    session = AsyncMock()
    context = database.session_factory.return_value
    context.__aenter__.return_value = session
    request = Request({"type": "http", "app": app})
    dependency = get_db_session(request)
    assert await anext(dependency) is session
    with pytest.raises(ValueError):
        await dependency.athrow(ValueError("failure"))
    session.rollback.assert_awaited_once()
    context.__aexit__.assert_awaited_once()


async def test_real_probe_logic():
    engine = MagicMock()
    connection = AsyncMock()
    engine.connect.return_value.__aenter__.return_value = connection
    assert await database_available(engine, 1)
    assert str(connection.execute.call_args.args[0]) == "SELECT 1"
    connection.execute.side_effect = RuntimeError("private-connection-details")
    assert not await database_available(engine, 1)
    redis = AsyncMock()
    redis.ping.return_value = True
    assert await redis_available(redis, 1)
    redis.ping.side_effect = ConnectionError("private-redis-details")
    assert not await redis_available(redis, 1)


async def test_probe_timeout():
    import asyncio

    redis = AsyncMock()

    async def slow_ping():
        await asyncio.sleep(1)

    redis.ping.side_effect = slow_ping
    assert not await redis_available(redis, 0.01)
