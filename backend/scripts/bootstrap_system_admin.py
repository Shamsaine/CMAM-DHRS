"""Console-only first RBAC administrator. Requires an existing active authentication account."""

import argparse
import asyncio
import sys

from pydantic import ValidationError

# Loads every ORM model, so that foreign keys between modules resolve (for example
# audit_events.location_id). Without it the script fails when run on its own.
import cmam_dhrs.db.metadata  # noqa: F401
from cmam_dhrs.core.config import get_settings
from cmam_dhrs.core.exceptions import ApplicationError
from cmam_dhrs.core.logging import configure_logging
from cmam_dhrs.db.session import Database
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.staff.schemas import StaffFields


async def bootstrap(email: str, profile: StaffFields):
    settings = get_settings()
    configure_logging(settings.log_level)
    database = Database(settings)
    try:
        async with database.session_factory() as db:
            result = await AccessService(db, settings).bootstrap(email, profile)
            print(f"System administrator assignment created: {result.id}.")
    finally:
        await database.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--first-name", required=True)
    parser.add_argument("--last-name", required=True)
    args = parser.parse_args()
    try:
        profile = StaffFields(first_name=args.first_name, last_name=args.last_name)
        asyncio.run(bootstrap(args.email, profile))
    except ApplicationError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    except (ValidationError, ValueError):
        print("Invalid email or staff name.", file=sys.stderr)
        return 1
    except Exception:
        print("Bootstrap failed. Check database connectivity and migrations.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
