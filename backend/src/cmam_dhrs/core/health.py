import asyncio
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def database_available(engine: AsyncEngine, timeout_seconds: float) -> bool:
    async def probe() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    return await _available(probe, timeout_seconds)


async def redis_available(client: Redis, timeout_seconds: float) -> bool:
    async def probe() -> None:
        if not await client.ping():
            raise RuntimeError("Redis ping failed")

    return await _available(probe, timeout_seconds)


async def _available(probe: Callable[[], Awaitable[None]], timeout_seconds: float) -> bool:
    try:
        async with asyncio.timeout(timeout_seconds):
            await probe()
    except Exception:
        return False
    return True
