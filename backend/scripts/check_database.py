"""Read-only PostgreSQL connectivity check, with credential-free output."""

import asyncio

from cmam_dhrs.core.config import get_settings
from cmam_dhrs.core.health import database_available
from cmam_dhrs.db.session import Database


async def main() -> int:
    settings = get_settings()
    database = Database(settings)
    try:
        available = await database_available(
            database.engine, settings.infrastructure_timeout_seconds
        )
        print("PostgreSQL: " + ("ok" if available else "unavailable"))
        return 0 if available else 1
    finally:
        await database.close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
