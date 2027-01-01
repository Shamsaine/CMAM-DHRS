"""TEST ONLY. Creates the browser-test administrator on the isolated *_e2e database.

Not part of the app and never run against the development database: it refuses any database
whose name does not end in "_e2e". It calls the same services as the console scripts
backend/scripts/create_bootstrap_account.py and backend/scripts/bootstrap_system_admin.py.

The password is generated here for an invented test account, printed once as JSON on stdout for
the Playwright global set-up (which keeps it in memory only), and never written to disk.
"""

import asyncio
import json
import secrets
import sys

from sqlalchemy.engine import make_url

from cmam_dhrs.core.config import get_settings
from cmam_dhrs.db.session import Database
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.auth.service import AuthService
from cmam_dhrs.modules.staff.schemas import StaffFields

EMAIL = "e2e.admin@example.com"


async def main() -> int:
    settings = get_settings()
    name = make_url(settings.database_url.get_secret_value()).database or ""
    if not name.endswith("_e2e"):
        print("Refusing: the database name must end in _e2e.", file=sys.stderr)
        return 2
    password = secrets.token_urlsafe(24)
    database = Database(settings)
    try:
        async with database.session_factory() as db:
            await AuthService(db, settings).bootstrap(EMAIL, password)
        async with database.session_factory() as db:
            profile = StaffFields(first_name="Test", last_name="Administrator")
            await AccessService(db, settings).bootstrap(EMAIL, profile)
    finally:
        await database.close()
    print(json.dumps({"email": EMAIL, "password": password}))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
