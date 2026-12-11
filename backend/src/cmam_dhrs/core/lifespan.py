import asyncio
import logging
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI

from cmam_dhrs.core.health import database_available, redis_available
from cmam_dhrs.db.session import Database
from cmam_dhrs.workers.queue import create_redis

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = app.state.settings
    async with AsyncExitStack() as resources:
        database = Database(settings)
        resources.push_async_callback(database.close)
        redis = create_redis(settings)
        resources.push_async_callback(redis.aclose)
        app.state.database = database
        app.state.redis = redis
        postgres_ok, redis_ok = await asyncio.gather(
            database_available(database.engine, settings.infrastructure_timeout_seconds),
            redis_available(redis, settings.infrastructure_timeout_seconds),
        )
        if not postgres_ok or (settings.redis_required and not redis_ok):
            raise RuntimeError("Required infrastructure is unavailable; check PostgreSQL and Redis")
        if not redis_ok:
            logger.warning("Redis unavailable; explicit optional-Redis policy is active")
        logger.info("Application started")
        try:
            yield
        finally:
            logger.info("Application stopping")
