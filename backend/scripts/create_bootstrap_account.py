"""Local, interactive first-account bootstrap. Never accepts passwords in CLI arguments."""

import argparse
import asyncio
import getpass
import sys
import warnings

# Loads every ORM model, so that foreign keys between modules resolve (for example
# audit_events.location_id). Without it the script fails when run on its own.
import cmam_dhrs.db.metadata  # noqa: F401
from cmam_dhrs.core.config import get_settings
from cmam_dhrs.core.logging import configure_logging
from cmam_dhrs.db.session import Database
from cmam_dhrs.modules.auth.exceptions import AuthError
from cmam_dhrs.modules.auth.schemas import normalize_email
from cmam_dhrs.modules.auth.security import validate_password
from cmam_dhrs.modules.auth.service import AuthService


async def create_account(email: str, password: str) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    database = Database(settings)
    try:
        async with database.session_factory() as session:
            account = await AuthService(session, settings).bootstrap(email, password)
            print(f"Created active authentication account {account.id}. No roles were assigned.")
    finally:
        await database.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    try:
        email = normalize_email(args.email)
        # Refuse getpass's unsafe fallback if no echo-free terminal is available.
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Password (15-128 characters): ")
            confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            print("Passwords do not match.", file=sys.stderr)
            return 1
        validate_password(password)
        asyncio.run(create_account(email, password))
    except AuthError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        return 1
    except ValueError:
        print("Invalid email address.", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        print(
            "Bootstrap requires an interactive terminal with password echo disabled.",
            file=sys.stderr,
        )
        return 1
    except Exception:
        print("Bootstrap failed. Check database connectivity and migrations.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
