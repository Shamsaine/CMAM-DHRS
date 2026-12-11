from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from cmam_dhrs.core.config import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        timeout = settings.infrastructure_timeout_seconds
        self.engine = create_async_engine(
            settings.database_url.get_secret_value(),
            pool_pre_ping=True,
            pool_timeout=timeout,
            echo=False,
            hide_parameters=True,
            connect_args={
                "timeout": timeout,
                "command_timeout": timeout,
                "server_settings": {"timezone": "UTC"},
            },
        )
        self.session_factory = async_sessionmaker(self.engine, expire_on_commit=False)

    async def close(self) -> None:
        await self.engine.dispose()


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """One session per request; services explicitly own commits/transaction boundaries."""
    async with request.app.state.database.session_factory() as session:
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise
        # Closing also rolls back any uncommitted transaction on success.
